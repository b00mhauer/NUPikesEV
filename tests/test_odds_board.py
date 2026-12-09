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
