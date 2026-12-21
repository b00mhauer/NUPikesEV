"""Smoke tests for the OllyBets odds board builder (scripts/odds_board.py).

Network is never touched here: the model half runs on a synthetic league, and
the parsing half runs on strings.
"""
import importlib.util, math, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("odds_board", ROOT / "scripts" / "odds_board.py")
ob = importlib.util.module_from_spec(spec)
sys.modules["odds_board"] = ob
spec.loader.exec_module(ob)


def test_norm_strips_suffix_accent_and_punctuation():
    assert ob.norm("James Cook III") == ob.norm("James Cook")
    assert ob.norm("Ja'Marr Chase") == "jamarrchase"
    assert ob.norm("Amon-Ra St. Brown") == "amonrastbrown"


def test_label_maps_espn_market_names():
    assert ob.label("Total Passing Yards (incl. overtime)") == "Pass yds"
    assert ob.label("Total Carries (incl. overtime)") == "Carries"
    assert ob.label("Total Punts") is None


def _league(n_final_weeks=2):
    """Six teams, so four playoff seats are a real cut rather than everybody.

    Team 1 scores far above its prior every week, team 6 far below, and the
    middle four are separated by a point or two -- which is what makes the
    points tiebreak do visible work.
    """
    scores = {1: 150.0, 2: 80.0, 3: 100.0, 4: 99.0, 5: 101.0, 6: 70.0}
    teams, weeks = [], []
    for tid in range(1, 7):
        teams.append({"team_id": tid, "abbrev": f"T{tid}", "owner": f"Owner{tid}",
                      "prior_weekly": {str(w): 100.0 for w in range(1, 4)},
                      "starters": [], "bench": [], "core": []})
    pairs = [(1, 2), (3, 4), (5, 6)]
    for w in range(1, n_final_weeks + 1):
        weeks.append({"week": w, "state": "final", "matchups": [
            {"home": h, "away": a, "home_points": scores[h], "away_points": scores[a]}
            for h, a in pairs]})
    weeks.append({"week": 3, "state": "future", "matchups": [
        {"home": 1, "away": 3}, {"home": 2, "away": 4}, {"home": 5, "away": 6}]})
    return {"season": 2026, "current_week": 3, "reg_season_weeks": 3,
            "sigma": 20.0, "tau_prior": 10.0, "teams": teams, "weeks": weeks}


def test_posterior_shifts_toward_observed_scoring_but_shrinks_it():
    """Two weeks of evidence moves a team, and the prior keeps it honest.

    Team 1 beat its 100-point prior by 50 a week and team 2 missed it by 20,
    so the shifts go the right way -- but each lands well short of the raw
    average, because with sigma 20 and tau 10 two games are not much evidence.
    That shrinkage is the whole reason the model does not chase one blow-up.
    """
    post = ob.posterior(_league())
    assert post[1]["shift"] > 0 and post[2]["shift"] < 0
    assert post[1]["shift"] < 50            # raw residual, before shrinking
    assert -20 < post[2]["shift"] < -1
    assert all(p["var"] > 0 for p in post.values())


def test_model_odds_favours_the_better_team_and_sums_to_four_seats():
    games, ply = ob.model_odds(_league(), sims=4000, seed=7)
    assert len(games) == 3
    one_three = [g for g in games if {g["h"], g["a"]} == {1, 3}][0]
    p_one = one_three["ph"] if one_three["h"] == 1 else 1 - one_three["ph"]
    # a ~17 point edge against a ~31 point spread of the margin: clear, not certain
    assert 0.6 < p_one < 0.85, p_one
    assert ply[1] > ply[2] > ply[6]
    assert ply[1] > 0.95 and ply[6] < 0.2
    # four seats are always filled, so the odds sum to exactly four
    assert math.isclose(sum(ply.values()), 4.0, abs_tol=0.02)


def test_playoff_odds_are_probabilities():
    _, ply = ob.model_odds(_league(), sims=2000, seed=11)
    assert all(0.0 <= v <= 1.0 for v in ply.values())


# ---- the bracket --------------------------------------------------------
def test_unplayed_share_counts_games_not_points():
    """A team short of its projection with every game over has nothing left.

    The tempting shortcut -- (projection - points) / projection -- reads an
    underperforming roster as one that still has players to come, and hands it
    variance it does not have. This keys off kickoff times instead.
    """
    team = {"lineup_now": [{"pro_team": 1, "proj": 50.0},
                           {"pro_team": 2, "proj": 50.0}]}
    hour = 60 * 60 * 1000
    now = 1_000_000 * hour
    # both games kicked off four hours ago: nothing left, however badly it went
    kick = {"1:15": now - 4 * hour, "2:15": now - 4 * hour}
    assert ob.unplayed_share(team, kick, 15, now) == 0.0
    # one game not yet started: half the projection is still to come
    kick = {"1:15": now - 4 * hour, "2:15": now + hour}
    assert ob.unplayed_share(team, kick, 15, now) == 0.5
    # one game exactly halfway through a three-hour game
    kick = {"1:15": now - 4 * hour, "2:15": now - 1.5 * hour}
    assert abs(ob.unplayed_share(team, kick, 15, now) - 0.25) < 1e-9


def test_unplayed_share_treats_unknown_kickoff_as_played():
    """A bye or a missing kickoff must not invent a game that never happens."""
    team = {"lineup_now": [{"pro_team": 99, "proj": 20.0}]}
    assert ob.unplayed_share(team, {}, 15, 0) == 0.0


def test_bracket_odds_stays_quiet_without_a_league_to_read():
    """No read_base, no bracket -- and crucially no exception.

    build() falls through to this for every week past the regular season, so a
    failure here empties the board's whole league market rather than one game.
    """
    assert ob.bracket_odds({"read_base": "", "league_id": 0}) == ([], {})
    assert ob.bracket_odds({"season": 2026, "league_id": 1}) == ([], {})


def test_kickoffs_indexes_by_team_and_week():
    pro = {"settings": {"proTeams": [
        {"id": 7, "proGamesByScoringPeriod": {"15": [{"date": 1234.0}], "16": []}},
        {"id": 9, "proGamesByScoringPeriod": {"15": [{"date": 5678.0}]}},
    ]}}
    assert ob.kickoffs(pro) == {"7:15": 1234.0, "9:15": 5678.0}


def test_live_projection_never_credits_unscored_points():
    """The bug this guards: a finished week priced off its pregame forecast.

    Brabston's week-15 slate ended on 79.4 against a pregame projection of
    113.8. Reading the stale field handed him 34 points he never scored and
    made him favourite in a semi-final he was losing by 25.
    """
    done = {"totalProjectedPoints": 113.8, "totalProjectedPointsLive": 79.4}
    assert ob.live_projection(done, 79.4, 0.0) == 79.4

    # mid-week: the live field is banked plus what is still to come
    mid = {"totalProjectedPoints": 108.3, "totalProjectedPointsLive": 125.8}
    assert ob.live_projection(mid, 118.3, 0.07) == 125.8


def test_live_projection_falls_back_to_banked_plus_unplayed():
    """With no live field, never return more than banked + what has yet to play."""
    stale = {"totalProjectedPoints": 113.8}
    # slate over: the pregame number must not leak in
    assert ob.live_projection(stale, 79.4, 0.0) == 79.4
    # half the lineup still to kick off
    assert abs(ob.live_projection(stale, 50.0, 0.5) - (50.0 + 56.9)) < 1e-9
