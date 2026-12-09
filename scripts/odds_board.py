"""Build the OllyBets odds board: real DraftKings lines plus our own model.

The artifact sandbox blocks outbound requests, so the page cannot fetch odds
itself. This builds the board and the caller writes it into the artifact's
database, where every open page picks it up within seconds.

Self-contained on purpose: it fetches the EV params from the public site and
does its own posterior + simulation in numpy, so it does not need the EV repo
checked out beside it. Run:  python3 scripts/odds_board.py --out board.json
"""
from __future__ import annotations
import argparse, json, math, re, sys, unicodedata, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PARAMS = "https://b00mhauer.github.io/NUPikesEV/ev_season.json"
CORE = "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl"
SITE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
ATHLETES = Path(__file__).resolve().parent.parent / "data" / "nfl_athletes.json"
EMOJI = Path(__file__).resolve().parent.parent / "data" / "commish_ranks.json"
UNIT_USD = 2

PROP_MARKETS = [("passing yards", "Pass yds"), ("rushing yards", "Rush yds"),
                ("receiving yards", "Rec yds"), ("receptions", "Receptions"),
                ("passing touchdowns", "Pass TDs"), ("carries", "Carries"),
                ("pass completions", "Completions")]


def get(url: str, timeout: int = 30):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def norm(name: str) -> str:
    n = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    n = n.lower().replace(".", "").replace("'", "")
    n = re.sub(r"\b(jr|sr|ii|iii|iv)\b", "", n)
    return re.sub(r"[^a-z]", "", n)


def label(kind: str):
    low = kind.lower()
    for needle, short in PROP_MARKETS:
        if needle in low:
            return short
    return None


# ---- our own model ---------------------------------------------------------
def posterior(params):
    """Same shrinkage the EV page uses: a team's shift and its variance."""
    s2 = params["sigma"] ** 2
    t2 = params["tau_prior"] ** 2
    out = {}
    for t in params["teams"]:
        resid = n = 0.0
        for wk in params["weeks"]:
            if wk.get("state") != "final":
                continue
            for m in wk["matchups"]:
                for side in ("home", "away"):
                    if m[side] != t["team_id"]:
                        continue
                    resid += m[f"{side}_points"] - t["prior_weekly"][str(wk["week"])]
                    n += 1
        prec = 1 / t2 + n / s2
        out[t["team_id"]] = {"shift": (resid / s2) / prec, "var": 1 / prec}
    return out


def model_odds(params, sims: int = 40000, seed: int = 20260101):
    """Win probability for each remaining matchup, and each team's playoff odds.

    Seeding is the bylaws' rule, not ESPN's: four best records, total points
    scored breaks every tie. Divisions do not enter into it.
    """
    import numpy as np
    rng = np.random.default_rng(seed)
    post = posterior(params)
    week = params["current_week"]
    teams = params["teams"]
    idx = {t["team_id"]: i for i, t in enumerate(teams)}
    sd = np.array([math.sqrt(params["sigma"] ** 2 + post[t["team_id"]]["var"])
                   for t in teams])
    mu = np.array([t["prior_weekly"][str(week)] + post[t["team_id"]]["shift"]
                   for t in teams])

    wins = np.zeros(len(teams))
    pf = np.zeros(len(teams))
    upcoming = None
    for wk in params["weeks"]:
        if wk["week"] > params["reg_season_weeks"]:
            continue
        if wk["week"] == week:
            upcoming = wk
            continue
        if wk.get("state") != "final":
            continue
        for m in wk["matchups"]:
            h, a = idx[m["home"]], idx[m["away"]]
            pf[h] += m["home_points"]; pf[a] += m["away_points"]
            if m["home_points"] > m["away_points"]: wins[h] += 1
            elif m["away_points"] > m["home_points"]: wins[a] += 1
            else: wins[h] += 0.5; wins[a] += 0.5
    if upcoming is None:
        return [], {}

    draw = rng.normal(mu, sd, size=(sims, len(teams)))
    W = np.tile(wins, (sims, 1))
    PF = np.tile(pf, (sims, 1)) + draw
    games = []
    for m in upcoming["matchups"]:
        h, a = idx[m["home"]], idx[m["away"]]
        hw = draw[:, h] > draw[:, a]
        W[:, h] += hw; W[:, a] += ~hw
        games.append({"h": m["home"], "a": m["away"], "ph": round(float(hw.mean()), 4)})

    key = W * 1e7 + PF                       # record first, points break ties
    order = np.argsort(-key, axis=1)
    made = np.zeros(len(teams))
    for seat in range(4):
        np.add.at(made, order[:, seat], 1)
    ply = {teams[i]["team_id"]: round(float(made[i] / sims), 4) for i in range(len(teams))}
    return games, ply


# ---- real lines ------------------------------------------------------------
def nfl_board(week: int, season: int):
    sb = get(f"{SITE}?dates={season}&seasontype=2&week={week}")
    out = []
    for e in sb.get("events", []):
        c = e["competitions"][0]
        sides = {x["homeAway"]: x["team"]["abbreviation"] for x in c["competitors"]}
        row = {"id": e["id"], "k": e["date"], "h": sides.get("home"),
               "a": sides.get("away"), "st": c["status"]["type"]["state"]}
        try:
            it = (get(f"{CORE}/events/{e['id']}/competitions/{e['id']}/odds")
                  .get("items") or [{}])[0]
            row.update({"d": it.get("details"), "ou": it.get("overUnder"),
                        "ov": it.get("overOdds"), "un": it.get("underOdds"),
                        "hm": (it.get("homeTeamOdds") or {}).get("moneyLine"),
                        "am": (it.get("awayTeamOdds") or {}).get("moneyLine"),
                        "hs": (it.get("homeTeamOdds") or {}).get("spreadOdds"),
                        "as": (it.get("awayTeamOdds") or {}).get("spreadOdds"),
                        "bk": (it.get("provider") or {}).get("name")})
        except Exception as exc:                       # a game with no market yet
            print(f"  no odds for {row['a']}@{row['h']}: {exc}", file=sys.stderr)
        out.append(row)
    return out


def props(games, rostered, athletes):
    """Every prop ESPN carries, kept only where a league team owns the player.

    The endpoint ignores `limit` and pages 25 at a time, so each game is a
    pageCount read followed by its pages.
    """
    found = []
    for g in games:
        eid = g["id"]
        base = f"{CORE}/events/{eid}/competitions/{eid}/odds/100/propBets"
        try:
            first = get(base)
        except Exception:
            continue
        items = list(first.get("items", []))
        pages = int(first.get("pageCount", 1) or 1)
        if pages > 1:
            with ThreadPoolExecutor(max_workers=8) as ex:
                for d in ex.map(lambda n: get(f"{base}?page={n}"), range(2, pages + 1)):
                    items += d.get("items", [])
        for it in items:
            short = label((it.get("type") or {}).get("name", ""))
            if not short:
                continue
            m = re.search(r"/athletes/(\d+)", (it.get("athlete") or {}).get("$ref", ""))
            if not m:
                continue
            name = athletes.get(m.group(1))
            owner = rostered.get(norm(name)) if name else None
            if not owner:
                continue
            line = ((it.get("current") or {}).get("target") or {}).get("value")
            if line is None:
                continue
            found.append({"p": name, "m": short, "l": line,
                          "g": f"{g['a']}@{g['h']}", "f": owner})
    by_player, seen = {}, set()
    for r in sorted(found, key=lambda r: (r["p"], r["m"])):
        if (r["p"], r["m"]) in seen:
            continue
        seen.add((r["p"], r["m"]))
        by_player.setdefault(r["p"], {"p": r["p"], "g": r["g"], "f": r["f"], "m": []})
        by_player[r["p"]]["m"].append({"m": r["m"], "l": r["l"]})
    return sorted(by_player.values(), key=lambda x: x["p"])


def load_athletes() -> dict:
    """ESPN ids to player names, cached because building it costs ~2,500 calls.

    The cache is a convenience, not a dependency: with no file on disk this
    rebuilds it from the 32 team rosters and writes it back, so a fresh
    container is slow once and fast after.
    """
    if ATHLETES.exists():
        try:
            return json.loads(ATHLETES.read_text())
        except Exception:
            pass
    print("  building athlete map (first run, a few minutes)...", file=sys.stderr)
    out = {}
    for team_id in range(1, 35):
        try:
            page = get(f"{CORE}/seasons/2026/teams/{team_id}/athletes?limit=200")
        except Exception:
            continue
        with ThreadPoolExecutor(max_workers=8) as ex:
            for a in ex.map(lambda it: _athlete(it["$ref"]), page.get("items", [])):
                if a:
                    out[a[0]] = a[1]
    try:
        ATHLETES.parent.mkdir(parents=True, exist_ok=True)
        ATHLETES.write_text(json.dumps(out))
    except Exception:
        pass
    return out


def _athlete(ref: str):
    try:
        a = get(ref, 15)
        return str(a["id"]), a.get("displayName", "")
    except Exception:
        return None


def build(skip_props: bool = False):
    params = get(PARAMS)
    week, season = params["current_week"], params["season"]
    owners = json.loads(EMOJI.read_text())["owners"] if EMOJI.exists() else {}

    def emoji_for(owner):
        for e, surname in owners.items():
            if str(surname).lower() in str(owner or "").lower():
                return e
        return ""

    rostered = {}
    for t in params["teams"]:
        for group in ("starters", "bench", "core"):
            for pl in (t.get(group) or []):
                nm = pl.get("name") if isinstance(pl, dict) else pl
                if nm:
                    rostered.setdefault(norm(nm), t["abbrev"])

    fan, ply = model_odds(params)
    games = nfl_board(week, season)
    athletes = load_athletes()
    board = {
        "week": week, "unit": UNIT_USD,
        "at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(timespec="seconds"),
        "teams": [{"id": t["team_id"], "ab": t["abbrev"],
                   "emoji": emoji_for(t.get("owner")),
                   "ply": ply.get(t["team_id"], 0)} for t in params["teams"]],
        "fan": fan,
        "nfl": [{k: g.get(k) for k in
                 ("k", "h", "a", "d", "ou", "ov", "un", "hm", "am", "hs", "as", "bk")}
                for g in games],
        "props": [] if skip_props else props(games, rostered, athletes),
    }
    return board


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="board.json")
    ap.add_argument("--skip-props", action="store_true")
    a = ap.parse_args()
    b = build(skip_props=a.skip_props)
    Path(a.out).write_text(json.dumps(b, separators=(",", ":")))
    print(f"{a.out}: week {b['week']} · {len(b['nfl'])} NFL games · "
          f"{len(b['fan'])} league games · {len(b['props'])} players with props "
          f"· {len(json.dumps(b))} bytes")


if __name__ == "__main__":
    main()
