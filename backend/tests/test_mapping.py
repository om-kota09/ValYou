"""Dollar mapping: the pool allocation conserves the budget and is monotone."""

import numpy as np
import pytest

from valyou.valuation.mapping import (
    MappingAssumptions,
    MappingError,
    allocate,
    points_above_replacement,
    value_given_pool,
)

A = MappingAssumptions(
    replacement_level=-2.0,
    budget=3.0e9,
    budget_basis="test",
    baseline_salary=1.2e6,
    pace=100.0,
    team_games=82,
)


def test_allocation_sums_to_budget_and_respects_baseline():
    rng = np.random.default_rng(0)
    par = rng.normal(50, 80, 450)
    v = allocate(par, A)
    assert v.sum() == pytest.approx(A.budget, rel=1e-12)
    assert v.min() >= A.baseline_salary - 1e-6
    # Players at or below replacement get exactly the baseline.
    assert np.allclose(v[par <= 0], A.baseline_salary)


def test_allocation_is_monotone_in_par():
    par = np.array([-10.0, 0.0, 5.0, 50.0, 200.0])
    v = allocate(par, A)
    assert np.all(np.diff(v) >= 0)


def test_budget_smaller_than_baseline_reserve_is_an_error():
    with pytest.raises(MappingError):
        allocate(np.ones(3000), A)


def test_value_given_pool_matches_allocation_for_pool_members():
    par = np.array([10.0, 20.0, 0.0, -5.0])
    small = MappingAssumptions(-2.0, 10e6, "t", 1e6, 100.0, 82)
    v = allocate(par, small)
    v2 = value_given_pool(par, small, len(par), float(np.maximum(par, 0).sum()))
    assert np.allclose(v, v2)


def test_par_scales_with_minutes_availability_and_contribution():
    base = points_above_replacement(2.0, 30, 0.9, A)
    assert points_above_replacement(2.0, 30, 0.45, A) == pytest.approx(base / 2)
    assert points_above_replacement(-2.0, 30, 0.9, A) == pytest.approx(0.0)
    assert points_above_replacement(2.0, 60, 0.9, A) == points_above_replacement(
        2.0, 48, 0.9, A
    )  # minutes clipped


def test_stored_pools_conserve_their_budget(demo, db):
    from sqlalchemy import func, select

    from valyou.db import models as m

    pool = db.execute(select(m.ValuationPool).order_by(m.ValuationPool.id.desc())).scalars().first()
    total = db.execute(
        select(func.sum(m.ValuationSnapshot.value)).where(
            m.ValuationSnapshot.season_id == pool.season_id,
            m.ValuationSnapshot.as_of == pool.as_of,
            m.ValuationSnapshot.model_run_id == pool.model_run_id,
        )
    ).scalar_one()
    assert total == pytest.approx(pool.budget, rel=1e-6)


@pytest.mark.parametrize("gamma", [1.0, 0.75, 0.5])
def test_concave_allocation_conserves_budget_and_is_monotone(gamma):
    rng = np.random.default_rng(1)
    par = rng.normal(50, 80, 450)
    v = allocate(par, A, exponent=gamma)
    assert v.sum() == pytest.approx(A.budget, rel=1e-12)
    order = np.argsort(par)
    assert np.all(np.diff(v[order]) >= -1e-6)
    assert np.allclose(v[par <= 0], A.baseline_salary)


def test_concave_allocation_compresses_the_top_and_matches_pool_evaluation():
    from valyou.valuation.mapping import allocation_weight

    rng = np.random.default_rng(2)
    par = rng.gamma(1.2, 60, 450)
    top = int(np.argmax(par))
    tops = [allocate(par, A, exponent=g)[top] for g in (1.0, 0.75, 0.5)]
    assert tops[0] > tops[1] > tops[2]
    for g in (1.0, 0.5):
        pooled = value_given_pool(par, A, len(par), float(allocation_weight(par, g).sum()), exponent=g)
        assert np.allclose(pooled, allocate(par, A, exponent=g))


def test_allocation_exponent_outside_unit_interval_is_rejected():
    with pytest.raises(MappingError):
        allocate(np.array([1.0, 2.0]), A, exponent=1.5)


def test_missing_salary_cap_is_a_clear_error_not_a_nan_budget():
    import pandas as pd

    from valyou.valuation.budget import fit_budget_model

    empty_logs = pd.DataFrame(columns=["game_type", "played", "season_id", "player_id", "minutes"])
    empty_sal = pd.DataFrame(columns=["season_id", "player_id", "amount"])
    bounds = pd.DataFrame(index=["2025-26", "2026-27"])
    bm = fit_budget_model(empty_logs, empty_sal, {"2025-26": 154_647_000.0, "2026-27": float("nan")}, bounds)
    budget, basis, baseline = bm.for_season("2025-26")
    assert basis == "extrapolated_payroll_ratio" and budget > 0 and baseline > 0
    with pytest.raises(ValueError, match="no salary cap for 2026-27"):
        bm.for_season("2026-27")


def test_season_in_progress_uses_scheduled_games_and_skips_unfinished_games():
    import pandas as pd

    from valyou.valuation.mapping import scheduled_games
    from valyou.valuation.snapshots import league_pace, team_games_for

    # Two teams, 20 finished games each (fewer than 80% of any schedule, demo's 40 included), plus one game the source has listed but not filled in.
    rows = []
    for gid in range(20):
        for team in (1, 2):
            rows.append(
                dict(
                    season_id="2026-27",
                    game_type="regular",
                    game_id=gid,
                    team_id=team,
                    played=1,
                    game_date=pd.Timestamp("2026-10-20") + pd.Timedelta(days=gid),
                    team_minutes=240.0,
                    possessions_est=500.0,
                )
            )
    rows.append(
        dict(
            rows[-1], game_id=99, game_date=pd.Timestamp("2026-11-09"), team_minutes=0.0, possessions_est=0.0
        )
    )
    logs = pd.DataFrame(rows)
    end = logs.game_date.max().date()

    assert league_pace(logs, "2026-27", end) == 100.0
    # A quarter of the way through, the last date in the data is not the end of the season.
    assert team_games_for(logs, "2026-27", end, end) == scheduled_games("2026-27")


def test_unflagged_salary_does_not_raise_the_copy_error_warning():
    from types import SimpleNamespace

    import pandas as pd

    from valyou.valuation.service import _salary_for

    sal = pd.DataFrame(
        {
            "player_id": [1, 2],
            "season_id": ["2026-27", "2026-27"],
            "amount": [16.9e6, 5e6],
            "basis": ["reported_annual_salary"] * 2,
            "team_label": ["Spurs", "Kings"],
            "source_key": ["deocheng_salaries"] * 2,
            "quality_flag": [None, "repeated_prior_season"],
        }
    ).astype({"quality_flag": "string", "season_id": "string"})
    ctx = SimpleNamespace(salaries=sal)
    assert _salary_for(ctx, 1, "2026-27")["quality_flag"] is None
    assert _salary_for(ctx, 2, "2026-27")["quality_flag"] == "repeated_prior_season"
