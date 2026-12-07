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
