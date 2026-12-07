"""Accolade features: honors strictly before the salary season, and only for the market model."""

from __future__ import annotations

import pandas as pd


def _acc(rows):
    return pd.DataFrame(rows, columns=["player_id", "season_id", "kind", "detail", "vote_share", "won"])


def test_accolade_features_use_only_seasons_before_the_salary_season():
    from valyou.features.accolades import accolade_features

    acc = _acc(
        [
            (1, "2019-20", "all_star", "selected", None, True),
            (1, "2021-22", "all_star", "selected", None, True),
            (1, "2022-23", "all_star", "selected", None, True),
            (1, "2022-23", "all_nba", "1st", 0.9, True),
            (1, "2022-23", "award", "mvp", 0.88, True),
            (1, "2023-24", "all_nba", "1st", 1.0, True),  # the salary season itself: must not count
            (2, "2021-22", "all_nba", "3rd", 0.2, True),
            (2, "2020-21", "all_nba", "2nd", 0.3, True),
            (2, "2022-23", "award", "mvp", 0.01, False),
        ]
    )
    f = accolade_features(acc, [1, 2, 3], "2023-24")
    assert (
        f.loc[1, "all_star_last"] == 1 and f.loc[1, "all_star_3y"] == 2 and f.loc[1, "all_star_career"] == 3
    )
    assert f.loc[1, "all_nba_last"] == 3 and f.loc[1, "all_nba_3y"] == 1
    assert f.loc[1, "mvp_share_last"] == 0.88 and f.loc[1, "award_wins_3y"] == 1
    assert f.loc[1, "supermax_eligible"] == 1
    # two All-NBA teams in the three prior seasons also qualify; a losing vote is not a win
    assert f.loc[2, "all_nba_last"] == 0 and f.loc[2, "supermax_eligible"] == 1
    assert f.loc[2, "award_wins_3y"] == 0
    assert (f.loc[3] == 0).all()
    # Moving the salary season back hides later honors.
    early = accolade_features(acc, [1], "2021-22")
    assert early.loc[1, "all_star_career"] == 1 and early.loc[1, "all_nba_3y"] == 0


def test_accolades_reach_only_market_features():
    from valyou.features.accolades import ACCOLADE_FEATURES
    from valyou.features.build import MODEL_FEATURES

    assert not set(ACCOLADE_FEATURES) & set(MODEL_FEATURES)  # contribution models never see them


def test_normalize_accolades_keeps_named_nba_honors():
    from valyou.ingest.normalize import normalize_accolades

    stars = pd.DataFrame(
        {
            "player": ["A Star", "Old Aba"],
            "player_id": ["stara01", "abaol01"],
            "season": [2024, 1975],
            "lg": ["NBA", "ABA"],
        }
    )
    teams = pd.DataFrame(
        {
            "season": [2024, 2024, 2024],
            "lg": ["NBA", "nba", "NBA"],
            "type": ["All-NBA", "all_nba", "All-NBA"],
            "number_tm": ["1st", "1st", "ORV"],
            "player": ["A Star", "A Star", "Vote Getter"],
            "player_id": ["stara01", "stara01", "votege01"],
            "share": [0.95, 0.95, 0.01],
        }
    )
    awards = pd.DataFrame(
        {
            "season": [2024, 2024],
            "award": ["nba mvp", "aba mvp"],
            "player": ["A Star", "Old Aba"],
            "player_id": ["stara01", "abaol01"],
            "share": [0.7, 1.0],
            "winner": ["t", "t"],
        }
    )
    out = normalize_accolades(stars, teams, awards)
    got = {(r.bbref_id, r.season_id, r.kind, r.detail) for r in out.itertuples()}
    assert got == {
        ("stara01", "2023-24", "all_star", "selected"),
        ("stara01", "2023-24", "all_nba", "1st"),
        ("stara01", "2023-24", "award", "mvp"),
    }
