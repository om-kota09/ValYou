"""Evaluation metrics in target units, with player-blocked bootstrap uncertainty."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr


def weighted_mae(y, p, w) -> float:
    return float(np.average(np.abs(np.asarray(y) - np.asarray(p)), weights=w))


def weighted_rmse(y, p, w) -> float:
    return float(np.sqrt(np.average((np.asarray(y) - np.asarray(p)) ** 2, weights=w)))


def _spearman(y, p) -> float | None:
    """Rank correlation; undefined (None) for fewer than three rows or a constant input."""
    if len(y) <= 2 or np.ptp(y) == 0 or np.ptp(p) == 0:
        return None
    return round(float(spearmanr(y, p).statistic), 4)


def metrics(y, p, w, lo=None, hi=None) -> dict:
    y, p, w = np.asarray(y, float), np.asarray(p, float), np.asarray(w, float)
    out = {
        "n": int(len(y)),
        "mae": round(weighted_mae(y, p, w), 4),
        "rmse": round(weighted_rmse(y, p, w), 4),
        "spearman": _spearman(y, p),
        "bias": round(float(np.average(p - y, weights=w)), 4),
    }
    if lo is not None and hi is not None:
        lo, hi = np.asarray(lo, float), np.asarray(hi, float)
        out["interval_coverage"] = round(float(np.average((y >= lo) & (y <= hi), weights=w)), 4)
        out["interval_mean_width"] = round(float(np.average(hi - lo, weights=w)), 4)
    return out


def blocked_bootstrap_mae(df: pd.DataFrame, pred_col: str, n_boot: int = 300, seed: int = 0) -> dict:
    """Resample players (not rows) to get a CI for weighted MAE."""
    rng = np.random.default_rng(seed)
    players = df.player_id.unique()
    groups = {pid: g for pid, g in df.groupby("player_id")}
    vals = []
    for _ in range(n_boot):
        pick = rng.choice(players, size=len(players), replace=True)
        s = pd.concat([groups[p] for p in pick])
        vals.append(weighted_mae(s.target, s[pred_col], s.weight))
    return {
        "mae_ci90": [round(float(np.percentile(vals, 5)), 4), round(float(np.percentile(vals, 95)), 4)],
        "n_boot": n_boot,
        "block": "player",
    }


def sliced_errors(df: pd.DataFrame, pred_col: str, slices: dict[str, pd.Series], min_n: int = 30) -> dict:
    out: dict = {}
    for name, key in slices.items():
        rows = []
        for val, g in df.groupby(key.reindex(df.index)):
            rows.append(
                {
                    "slice": str(val),
                    "n": int(len(g)),
                    "mae": round(weighted_mae(g.target, g[pred_col], g.weight), 4)
                    if g.weight.sum() > 0
                    else None,
                    "small_sample": bool(len(g) < min_n),
                }
            )
        out[name] = rows
    return out
