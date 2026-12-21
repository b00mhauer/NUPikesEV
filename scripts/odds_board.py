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


GAME_MS = 3 * 60 * 60 * 1000          # a football game, start to whistle


def kickoffs(pro):
    """{proTeamId:week -> kickoff in epoch ms}, from ESPN's pro schedule."""
    out = {}
    for t in (((pro or {}).get("settings") or {}).get("proTeams") or []):
        for wk, games in (t.get("proGamesByScoringPeriod") or {}).items():
            for g in (games or []):
                if g.get("date"):
                    out[f"{t['id']}:{int(wk)}"] = float(g["date"])
    return out


def unplayed_share(team, kick, week, now_ms=None):
    """Share of a roster's projected points whose games have yet to be played.

    Not the same thing as the share of its projection it has yet to score: a
    team can be eighty points short of its projection with every player's game
    already over, and pricing that as "still to come" hands it variance it has
    not got. Mirrors playedFraction() in ev_sim.js so the page and the board
    put the same number on the same game.
    """
    if now_ms is None:
        now_ms = __import__("time").time() * 1000
    total = left = 0.0
    for p in (team.get("lineup_now") or []):
        proj = float(p.get("proj") or 0)
        ko = kick.get(f"{p.get('pro_team')}:{week}")
        if not ko:
            played = 1.0                       # bye, or a kickoff we don't know
        elif now_ms <= ko:
            played = 0.0
        else:
            played = min(1.0, (now_ms - ko) / GAME_MS)
        total += proj
        left += proj * (1 - played)
    return (left / total) if total > 0 else 0.0


def live_projection(side, points, left):
    """What a side is now expected to finish the scoring period on.

    ESPN ships two projections and only one of them is alive. `totalProjected
    Points` is the PREGAME forecast and never moves, so a side whose slate is
    over still reads as what it was expected to score rather than what it did
    -- it had a semi-finalist on 113.8 with his week complete on 79.4, handing
    him 34 points he never scored. `totalProjectedPointsLive` converges to the
    real total as games finish. Without it, banked plus the share still to
    kick off is the honest answer.
    """
    pl = side.get("totalProjectedPointsLive")
    if pl is not None:
        return float(pl) or points
    return points + left * float(side.get("totalProjectedPoints") or 0)


def bracket_odds(params):
    """Price the playoff bracket off the live scoreboard.

    The regular season ends at week 14, after which `model_odds` has no
    matchups left to simulate and the board's league market goes empty. ESPN
    carries the bracket as its own matchup periods tagged WINNERS_BRACKET, and
    a period spans every NFL week of its round -- two for the semi-final, one
    for the final -- so the running total IS the aggregate the round is decided
    on. A side's finishing total is what is banked, plus the rest of the week
    in progress, plus a full draw for each week of the round still to come.

    Returns (games, champ) in the same shape model_odds gives, so the board
    and the page stay interchangeable.
    """
    import numpy as np
    base = params.get("read_base")
    if not base or not params.get("league_id"):
        return [], {}
    # mMatchupScore carries the bracket but only the PREGAME projection;
    # mScoreboard carries the live one but no bracket. Both, in one call.
    url = (f"{base}/seasons/{params['season']}/segments/0/leagues/"
           f"{params['league_id']}?view=mMatchupScore&view=mScoreboard"
           f"&scoringPeriodId={params['current_week']}")
    try:
        sched = get(url)
        kick = kickoffs(get(f"{base}/seasons/{params['season']}?view=proTeamSchedules_wl"))
    except Exception:
        return [], {}

    post = posterior(params)
    by_id = {t["team_id"]: t for t in params["teams"]}
    s2 = params["sigma"] ** 2
    reg = params["reg_season_weeks"]

    rounds = {}
    for m in sched.get("schedule", []):
        if m.get("playoffTierType") != "WINNERS_BRACKET":
            continue
        mp = m.get("matchupPeriodId") or 0
        if mp <= reg:
            continue
        sides = {}
        for which in ("home", "away"):
            s = m.get(which) or {}
            tid = s.get("teamId")
            if tid is None or tid not in by_id:
                break
            live = s.get("totalPointsLive")
            pts = float(s.get("totalPoints") or 0 if live is None else live)
            left = unplayed_share(by_id[tid], kick, params["current_week"])
            # totalProjectedPoints is the PREGAME number and never moves, so a
            # finished week still reads as its forecast rather than its result.
            # totalProjectedPointsLive converges to the real total; without it,
            # fall back to what is banked plus what has yet to kick off.
            proj = live_projection(s, pts, left)
            sides[which] = {"team": tid, "points": pts, "proj": proj, "left": left}
        if len(sides) == 2:
            rounds.setdefault(mp, []).append(
                (sides, (m.get("winner") or "UNDECIDED") != "UNDECIDED"))
    if not rounds:
        return [], {}

    first = min(rounds)
    # round 1 is the two-week semi-final; every round after it is one week
    weeks = 2 if first == min(rounds) else 1
    lengths = params.get("playoff_round_weeks") or {"1": 2, "2": 1}

    def price(period):
        n = int(lengths.get(str(period - first + 1), 2 if period == first else 1))
        out = []
        for sides, done in rounds[period]:
            mu, sd = {}, {}
            for which, s in sides.items():
                tid = s["team"]
                prior = by_id[tid]["prior_playoff"] + post[tid]["shift"]
                left = max(0.0, min(1.0, s["left"]))
                m_ = s["proj"] + max(0, n - 1) * prior
                var = (s2 + post[tid]["var"]) * (left + max(0, n - 1))
                if done:
                    m_, var = s["points"], 0.0
                mu[which], sd[which] = m_, math.sqrt(var)
            sp = math.sqrt(sd["home"] ** 2 + sd["away"] ** 2)
            ph = (0.5 if mu["home"] == mu["away"] else float(mu["home"] > mu["away"])) if sp <= 0 \
                else float(0.5 * (1 + math.erf((mu["home"] - mu["away"]) / (sp * math.sqrt(2)))))
            out.append({"h": sides["home"]["team"], "a": sides["away"]["team"],
                        "ph": round(ph, 4),
                        "hp": round(sides["home"]["points"], 1),
                        "ap": round(sides["away"]["points"], 1),
                        "rd": "semi" if period == first else "final",
                        "wk": n})
        return out

    semis = price(first)
    games = semis + (price(first + 1) if (first + 1) in rounds else [])

    # title odds: win your half, then beat whoever comes out of the other
    champ = {}
    if len(semis) == 2:
        def edge(x, y):
            mx = by_id[x]["prior_playoff"] + post[x]["shift"]
            my = by_id[y]["prior_playoff"] + post[y]["shift"]
            sp = math.sqrt(2 * s2 + post[x]["var"] + post[y]["var"])
            return 0.5 if sp <= 0 else float(0.5 * (1 + math.erf((mx - my) / (sp * math.sqrt(2)))))
        branches = [[(g["h"], g["ph"]), (g["a"], 1 - g["ph"])] for g in semis]
        for me, pm in branches[0] + branches[1]:
            other = branches[1] if any(me == x for x, _ in branches[0]) else branches[0]
            champ[me] = round(pm * sum(pf * edge(me, foe) for foe, pf in other), 4)
    return games, champ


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

    # Past week 14 there is no regular season left to simulate -- the league
    # market is the bracket, and model_odds would raise on the missing prior.
    if week > params["reg_season_weeks"]:
        fan, ply = bracket_odds(params)
    else:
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
