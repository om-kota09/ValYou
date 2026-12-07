"""Contribution-to-dollar mapping: replacement-value allocation of a declared budget.

Formula, per season and snapshot date, over a fixed reference pool P (every player with a
played regular-season game in that season through the as-of date; never a UI-filtered list):

    games_i   = team_games * availability_i
    poss_i    = expected_mpg_i * games_i * pace / 48                 [on-court possessions]
    PAR_i     = (contribution_i - R) * poss_i / 100                  [points of margin above replacement]
    value_i   = B + (Budget - |P| * B) * max(PAR_i, 0) / sum_P max(PAR_j, 0)   [USD]

where contribution is in points per 100 possessions (RAPTOR scale), R is the declared
replacement level on that scale, B the baseline compensation reserved per pool player, and
Budget the declared total compensation pool. Sum of value over P equals Budget exactly.

Allocation shape: the share can use max(PAR, 0) ** gamma instead of max(PAR, 0). gamma = 1
(the served default) is linear. 0 < gamma < 1 is concave: it compresses the top of the scale,
closer to how max contracts cap star salaries, while still conserving the budget and keeping
value monotone in PAR. It is reported as a sensitivity, not served.

Units never mix: points/100 poss -> points (via possessions) -> share of positive points
-> dollars (via the budget). There is no dollars-per-win constant.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

SCHEDULED_GAMES = {"2011-12": 66, "2020-21": 72}


def scheduled_games(season_id: str) -> int:
    from valyou.config import get_settings

    if get_settings().data_mode == "demo":
        from valyou.demo import DEMO_TEAM_GAMES

        return DEMO_TEAM_GAMES
    return SCHEDULED_GAMES.get(season_id, 82)


@dataclass(frozen=True)
class MappingAssumptions:
    replacement_level: float  # points per 100 possessions vs league average
    budget: float  # USD
    budget_basis: str
    baseline_salary: float  # USD reserved per pool player
    pace: float  # team possessions per 48 minutes
    team_games: int

    def to_dict(self) -> dict:
        return asdict(self)


DEFAULT_REPLACEMENT_LEVEL = -2.0
CONCAVE_EXPONENTS = (0.75, 0.5)


class MappingError(ValueError):
    pass


def points_above_replacement(contribution, expected_mpg, availability, a: MappingAssumptions) -> np.ndarray:
    c = np.asarray(contribution, dtype=float)
    mpg = np.clip(np.asarray(expected_mpg, dtype=float), 0.0, 48.0)
    av = np.clip(np.asarray(availability, dtype=float), 0.0, 1.0)
    poss = mpg * a.team_games * av * a.pace / 48.0
    return (c - a.replacement_level) * poss / 100.0


def residual_budget(a: MappingAssumptions, pool_size: int) -> float:
    r = a.budget - pool_size * a.baseline_salary
    if r < 0:
        raise MappingError("baseline reserve exceeds budget; lower baseline or raise budget")
    return r


def allocation_weight(par, exponent: float = 1.0) -> np.ndarray:
    """Allocation weight of each player: max(PAR, 0) ** exponent, with 0 < exponent <= 1."""
    if not 0.0 < exponent <= 1.0:
        raise MappingError("allocation exponent must be in (0, 1]")
    pos = np.maximum(np.asarray(par, dtype=float), 0.0)
    return pos if exponent == 1.0 else pos**exponent


def allocate(par_pool, a: MappingAssumptions, exponent: float = 1.0) -> np.ndarray:
    """Allocate the budget across the full reference pool. Sums to a.budget exactly."""
    par = np.asarray(par_pool, dtype=float)
    if not np.all(np.isfinite(par)):
        raise MappingError("non-finite PAR in pool")
    n = len(par)
    if n == 0:
        return np.array([])
    resid = residual_budget(a, n)
    w = allocation_weight(par, exponent)
    total = w.sum()
    if total <= 0:
        # No one above replacement: split the residual evenly (documented degenerate case).
        return np.full(n, a.baseline_salary + resid / n)
    return a.baseline_salary + resid * w / total


def value_given_pool(
    par, a: MappingAssumptions, pool_size: int, total_weight: float, exponent: float = 1.0
) -> np.ndarray:
    """Value for players evaluated against a stored pool (e.g. a custom window or scenario).

    The pool denominator (sum of allocation weights; total positive PAR when linear) is held
    fixed, so evaluating one player never changes anyone else.
    """
    par = np.asarray(par, dtype=float)
    resid = residual_budget(a, pool_size)
    if total_weight <= 0:
        return np.full(par.shape, a.baseline_salary + resid / max(pool_size, 1))
    return a.baseline_salary + resid * allocation_weight(par, exponent) / total_weight


def sensitivity(
    contribution: float,
    expected_mpg: float,
    availability: float,
    a: MappingAssumptions,
    pool_size: int,
    total_positive_par: float,
) -> list[dict]:
    """One-at-a-time sensitivity of a single player's value to the declared assumptions.

    When the replacement level moves, every pool player's PAR moves; the pool total is
    re-derived with a first-order adjustment: each pool player's PAR shifts by delta*poss/100
    and we approximate the pool's possession total from the stored pool.
    """
    out = []
    base = float(
        value_given_pool(
            points_above_replacement(contribution, expected_mpg, availability, a),
            a,
            pool_size,
            total_positive_par,
        )[()]
    )
    for label, field, factors in (
        ("Budget", "budget", (0.9, 1.1)),
        ("Baseline per player", "baseline_salary", (0.75, 1.25)),
    ):
        for f in factors:
            a2 = MappingAssumptions(**{**a.to_dict(), field: getattr(a, field) * f})
            try:
                v = float(
                    value_given_pool(
                        points_above_replacement(contribution, expected_mpg, availability, a2),
                        a2,
                        pool_size,
                        total_positive_par,
                    )[()]
                )
            except MappingError:
                v = None
            out.append(
                {"assumption": label, "change": f"x{f}", "value": v, "delta": None if v is None else v - base}
            )
    for av in (max(0.0, availability - 0.15), min(1.0, availability + 0.1)):
        v = float(
            value_given_pool(
                points_above_replacement(contribution, expected_mpg, av, a), a, pool_size, total_positive_par
            )[()]
        )
        out.append(
            {"assumption": "Availability", "change": f"{av:.0%} of games", "value": v, "delta": v - base}
        )
    for mp in (max(0.0, expected_mpg - 6), min(48.0, expected_mpg + 6)):
        v = float(
            value_given_pool(
                points_above_replacement(contribution, mp, availability, a), a, pool_size, total_positive_par
            )[()]
        )
        out.append(
            {"assumption": "Minutes per game", "change": f"{mp:.0f} mpg", "value": v, "delta": v - base}
        )
    return out
