"""Estimate shrinkage strength (pseudo-possessions) on earlier seasons only.

Procedure: at fixed in-season cutoffs of the fitting seasons, blend the last 30 days of
evidence with the prior at each candidate k and score the blended rate against the same
player's observed rate over the *following* 30 days (possession-weighted squared error,
normalized per stat by its variance). The k with the lowest error is kept. The model test
seasons are never used.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from valyou.features.build import ShrinkageParams, _rates, _sums, features_as_of

BOX_TARGETS = ["pts_100", "ast_100", "tov_100", "oreb_100", "dreb_100", "stl_100", "blk_100", "ts_pct"]
GRID = [0.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0, 16000.0]


def fit_shrinkage(logs: pd.DataFrame, fit_seasons: list[str], months=(12, 1, 2, 3)) -> ShrinkageParams:
    cutoffs: list[date] = []
    for sid in fit_seasons:
        y0 = int(sid[:4])
        for mth in months:
            y = y0 if mth >= 7 else y0 + 1
            cutoffs.append(date(y, mth, 15))
    reg = logs[logs.game_type == "regular"]
    box_err = {k: 0.0 for k in GRID}
    pm_err = {k: 0.0 for k in GRID}
    n_obs = 0
    for c in cutoffs:
        fut = reg[(reg.game_date > pd.Timestamp(c)) & (reg.game_date <= pd.Timestamp(c + timedelta(days=30)))]
        fs = _sums(fut)
        fs = fs[fs.on_poss >= 100]
        if fs.empty:
            continue
        fr = _rates(fs)
        w = fs["on_poss"]
        var = {
            s: np.average((fr[s] - np.average(fr[s].fillna(fr[s].mean()), weights=w)) ** 2, weights=w)
            for s in BOX_TARGETS + ["pm_100"]
        }
        for k in GRID:
            p = ShrinkageParams(k_box=k, k_pm=k)
            f = features_as_of(reg, as_of=c, window_start=c - timedelta(days=29), params=p).reindex(fs.index)
            ok = f["pts_100"].notna()
            for s in BOX_TARGETS:
                m = ok & fr[s].notna() & f[s].notna()
                box_err[k] += float(
                    np.sum(w[m] * (f.loc[m, s] - fr.loc[m, s]) ** 2) / var[s] / len(BOX_TARGETS)
                )
            m = ok & fr["pm_100"].notna()
            pm_err[k] += float(np.sum(w[m] * (f.loc[m, "pm_100"] - fr.loc[m, "pm_100"]) ** 2) / var["pm_100"])
        n_obs += len(fs)
    kb = min(box_err, key=box_err.get)
    kp = min(pm_err, key=pm_err.get)
    return ShrinkageParams(
        k_box=kb,
        k_pm=kp,
        source="fitted",
        evidence={
            "fit_seasons": fit_seasons,
            "cutoffs": [c.isoformat() for c in cutoffs],
            "player_windows": n_obs,
            "box_error_by_k": {str(k): round(v, 2) for k, v in box_err.items()},
            "pm_error_by_k": {str(k): round(v, 2) for k, v in pm_err.items()},
            "method": "30-day window + 365-day prior vs next-30-day observed rates; possession-weighted normalized SSE",
        },
    )
