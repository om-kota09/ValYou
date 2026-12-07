"""Point-in-time correctness: nothing after the cutoff can influence features or targets."""

from datetime import date

import pandas as pd
import pytest
from helpers import make_logs

from valyou.features.build import ShrinkageParams, features_as_of
from valyou.features.windows import WindowError, resolve_window
from valyou.modeling.datasets import next_season, prev_season


def _base():
    return make_logs(
        [
            {"player_id": p, "day": d, "pts": 10 + p, "fga": 8, "plus_minus": p}
            for p in (1, 2)
            for d in range(0, 40, 2)
        ]
    )


def test_future_games_do_not_change_features():
    logs = _base()
    as_of = date(2015, 11, 20)
    before = features_as_of(logs, as_of=as_of, window_start=date(2015, 11, 1), params=ShrinkageParams())
    future = make_logs(
        [{"player_id": 1, "day": 25, "pts": 99, "fga": 1, "plus_minus": 60, "game_id": 99999999}]
    )
    mutated = pd.concat([logs, future], ignore_index=True)
    # Also rewrite every existing game after the cutoff.
    mutated.loc[mutated.game_date > pd.Timestamp(as_of), ["pts", "plus_minus"]] = 500
    after = features_as_of(mutated, as_of=as_of, window_start=date(2015, 11, 1), params=ShrinkageParams())
    pd.testing.assert_frame_equal(before, after)


def test_window_end_is_capped_at_cutoff():
    logs = _base()
    f = features_as_of(
        logs,
        as_of=date(2015, 11, 10),
        window_start=date(2015, 11, 1),
        window_end=date(2016, 1, 1),
        params=ShrinkageParams(),
    )
    assert f.win_games.max() == 5  # days 0,2,4,6,8 only


def test_windows_reject_inverted_or_future_ranges():
    with pytest.raises(WindowError):
        resolve_window(
            "custom",
            date(2016, 1, 1),
            season_start=date(2015, 10, 27),
            start=date(2016, 1, 5),
            end=date(2016, 1, 2),
        )


def test_contribution_target_is_next_season_and_market_features_are_prior_season(demo, db):
    from valyou.features.store import current_data_version, load_impact, load_logs
    from valyou.modeling.datasets import build_contribution_dataset
    from valyou.modeling.registry import get_or_fit_shrinkage

    dv = current_data_version(db)
    logs = load_logs(db, dv)
    params = get_or_fit_shrinkage(logs, dv)
    ds = build_contribution_dataset(logs, load_impact(db), params)
    # Every feature row is from a season strictly before the season its target describes.
    assert (ds.target_season == ds.feature_season.map(next_season)).all()
    # Features were computed at the feature season's last game, before any target-season game.
    bounds = logs[logs.game_type == "regular"].groupby("season_id").game_date.agg(["min", "max"])
    for fs, grp in ds.groupby("feature_season"):
        assert (pd.to_datetime(grp.as_of) <= bounds.loc[fs, "max"]).all()
        nxt = next_season(fs)
        if nxt in bounds.index:
            assert (pd.to_datetime(grp.as_of) < bounds.loc[nxt, "min"]).all()
    assert next_season("2015-16") == "2016-17" and prev_season("2016-17") == "2015-16"
