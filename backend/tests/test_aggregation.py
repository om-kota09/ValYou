"""Rates are pooled sums over possessions, never averages of per-game rates."""

import numpy as np
import pytest
from helpers import make_logs

from valyou.features.build import ShrinkageParams, features_as_of

NO_SHRINK = ShrinkageParams(k_box=1e-9, k_pm=1e-9, k_prior_league=1e-9, k_minutes_games=1e-9)


def test_pooled_rates_weight_by_possessions():
    # A 48-minute 40-point game and a 12-minute 2-point game.
    logs = make_logs(
        [
            {"player_id": 7, "day": 0, "minutes": 48.0, "pts": 40, "fga": 30, "fta": 5},
            {"player_id": 7, "day": 2, "minutes": 12.0, "pts": 2, "fga": 4, "fta": 0},
        ]
    )
    f = features_as_of(
        logs, as_of=logs.game_date.max().date(), window_start=logs.game_date.min().date(), params=NO_SHRINK
    )
    on_poss = 100 * 48 / 48 + 100 * 12 / 48  # on-court possessions: team possessions * minutes / game minutes
    assert f.loc[7, "pts_100"] == pytest.approx(100 * 42 / on_poss, rel=1e-6)
    per_game_mean = np.mean([100 * 40 / (100 * 48 / 48), 100 * 2 / (100 * 12 / 48)])
    assert abs(f.loc[7, "pts_100"] - per_game_mean) > 1  # differs from the naive average of rates


def test_true_shooting_pools_attempts():
    logs = make_logs(
        [
            {"player_id": 1, "day": 0, "pts": 30, "fga": 20, "fta": 10},
            {"player_id": 1, "day": 1, "pts": 2, "fga": 10, "fta": 0},
        ]
    )
    f = features_as_of(
        logs, as_of=logs.game_date.max().date(), window_start=logs.game_date.min().date(), params=NO_SHRINK
    )
    assert f.loc[1, "ts_pct"] == pytest.approx(32 / (2 * (30 + 0.44 * 10)), rel=1e-4)


def test_shrinkage_pulls_small_samples_toward_prior():
    logs = make_logs(
        [{"player_id": 1, "day": d, "minutes": 30, "pts": 20, "fga": 15} for d in range(0, 60, 2)]
        + [{"player_id": 1, "day": 400, "minutes": 5, "pts": 12, "fga": 5}]
    )
    as_of = logs.game_date.max().date()
    raw = features_as_of(logs, as_of=as_of, window_start=as_of, params=NO_SHRINK)
    shrunk = features_as_of(
        logs, as_of=as_of, window_start=as_of, params=ShrinkageParams(k_box=1000, k_pm=2000)
    )
    assert raw.loc[1, "win_games"] == 1
    # One hot 5-minute game should not move the blended estimate anywhere near the raw window rate.
    assert shrunk.loc[1, "pts_100"] < raw.loc[1, "pts_100"]
