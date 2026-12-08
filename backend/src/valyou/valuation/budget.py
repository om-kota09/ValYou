"""Declared compensation budget per season.

Basis "estimated_league_payroll": the sum of reported salaries of reference-pool players
with a salary record, divided by the share of pool minutes those players account for (so the
few unmatched, mostly low-minute players are represented at the covered players' average
cost per minute). This approximates observed league spending; it is NOT 30 x cap.

Seasons without salary data use "extrapolated_payroll_ratio": 30 x cap x the median
payroll-to-(30 x cap) ratio of the seasons that have data. Baseline compensation per pool
player is the 10th percentile of reported salaries among covered players with 20+ games
(close to the minimum-contract tier), expressed as a share of cap for extrapolation.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class BudgetModel:
    by_season: dict[str, dict] = field(default_factory=dict)
    caps: dict[str, float] = field(default_factory=dict)
    median_ratio: float = 1.0
    median_baseline_share: float = 0.01

    def for_season(self, season_id: str) -> tuple[float, str, float]:
        cap = self.caps.get(season_id)
        if season_id in self.by_season:
            d = self.by_season[season_id]
            return d["budget"], "estimated_league_payroll", d["baseline"]
        if cap is None:
            raise ValueError(
                f"no salary cap for {season_id}: add the league-announced figure to "
                "valyou/reference/cap.py, then re-run ingestion"
            )
        return 30 * cap * self.median_ratio, "extrapolated_payroll_ratio", cap * self.median_baseline_share

    def detail(self, season_id: str) -> dict:
        if season_id in self.by_season:
            return {k: v for k, v in self.by_season[season_id].items()}
        return {
            "basis": "extrapolated_payroll_ratio",
            "ratio_used": self.median_ratio,
            "baseline_share_used": self.median_baseline_share,
            "cap": self.caps.get(season_id),
            "note": "No salary records for this season; budget extrapolated from seasons with data.",
        }


def fit_budget_model(
    logs: pd.DataFrame, salaries: pd.DataFrame, caps: dict, bounds: pd.DataFrame, min_coverage: float = 0.6
) -> BudgetModel:
    # Caps come from a DataFrame column, so a missing cap arrives as NaN (which is truthy).
    caps = {k: float(v) for k, v in caps.items() if v is not None and pd.notna(v) and v > 0}
    bm = BudgetModel(caps=caps)
    reg = logs[(logs.game_type == "regular") & (logs.played == 1)]
    ratios, base_shares = [], []
    for sid in bounds.index:
        cap = caps.get(sid)
        sal = (
            salaries[salaries.season_id == sid].drop_duplicates("player_id").set_index("player_id")["amount"]
        )
        if not cap or sal.empty:
            continue
        mins = reg[reg.season_id == sid].groupby("player_id")["minutes"].sum()
        games = reg[reg.season_id == sid].groupby("player_id").size()
        covered = mins.index.intersection(sal.index)
        coverage = float(mins.loc[covered].sum() / mins.sum()) if mins.sum() else 0.0
        if coverage < min_coverage:
            continue
        observed = float(sal.loc[covered].sum())
        est = observed / coverage
        regular = covered.intersection(games[games >= 20].index)
        baseline = float(np.percentile(sal.loc[regular], 10)) if len(regular) else 0.0
        ratio = est / (30 * cap)
        bm.by_season[sid] = {
            "basis": "estimated_league_payroll",
            "budget": est,
            "baseline": baseline,
            "observed_salary_sum": observed,
            "pool_players": int(len(mins)),
            "pool_players_with_salary": int(len(covered)),
            "minutes_coverage": round(coverage, 4),
            "ratio_to_30x_cap": round(ratio, 4),
            "cap": cap,
        }
        ratios.append(ratio)
        base_shares.append(baseline / cap)
    if ratios:
        bm.median_ratio = float(np.median(ratios))
        bm.median_baseline_share = float(np.median(base_shares))
    return bm
