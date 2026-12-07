"""Interval coverage at in-season cutoffs.

The conformal intervals are calibrated on features taken at the end of a season, but the app
also serves estimates at each monthly snapshot while the season is in progress. This check
replays the champion models at every snapshot date of the held-out feature seasons (the
seasons whose targets were used only for calibration and testing) and measures, per cutoff:
coverage of the 80% interval, weighted MAE and mean interval width.

Features at each cutoff use only games on or before that date. The target is the same as in
training (next-season RAPTOR, or next-season salary share of cap), so the numbers are
comparable with the model card.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from valyou.features.accolades import with_accolades
from valyou.features.build import features_as_of, season_bounds, snapshot_dates
from valyou.features.store import (
    current_data_version,
    load_accolades,
    load_impact,
    load_logs,
    load_salaries,
    load_seasons,
)
from valyou.modeling.datasets import prev_season
from valyou.modeling.registry import (
    CONTRIBUTION_SPLITS,
    MARKET_SPLITS,
    get_or_fit_shrinkage,
    load_champion,
    predict,
)


def _targets(session: Session, kind: str, target_season: str) -> pd.DataFrame:
    """Index player_id; columns target, weight."""
    if kind == "contribution":
        imp = load_impact(session)
        t = imp[(imp.source == "raptor_modern") & (imp.season_id == target_season) & (imp.minutes >= 250)]
        t = t.drop_duplicates("player_id").set_index("player_id")
        return pd.DataFrame({"target": t.total, "weight": t.minutes.clip(upper=2500) / 2500})
    sal = load_salaries(session)
    caps = dict(zip(*load_seasons(session)[["season_id", "salary_cap"]].values.T, strict=True))
    cap = caps.get(target_season)
    s = sal[(sal.season_id == target_season) & sal.quality_flag.isna()].drop_duplicates("player_id")
    if not cap or s.empty:
        return pd.DataFrame(columns=["target", "weight"])
    s = s.set_index("player_id")
    return pd.DataFrame({"target": s.amount / cap, "weight": 1.0})


def coverage_by_cutoff(session: Session, kinds: tuple[str, ...] = ("contribution", "market")) -> list[dict]:
    data_version = current_data_version(session)
    logs = load_logs(session, data_version)
    params = get_or_fit_shrinkage(logs, data_version)
    bounds = season_bounds(logs)
    accolades = load_accolades(session)
    splits = {"contribution": CONTRIBUTION_SPLITS, "market": MARKET_SPLITS}
    rows: list[dict] = []
    for kind in kinds:
        champ = load_champion(session, kind)
        if champ is None:
            continue
        run, art = champ
        for role, target_season in (("calibration", splits[kind].calib), ("test", splits[kind].test)):
            fs = prev_season(target_season)
            if fs not in bounds.index:
                continue
            tgt = _targets(session, kind, target_season)
            if tgt.empty:
                continue
            start = bounds.loc[fs, "start"].date()
            for d in snapshot_dates(bounds, fs):
                f = features_as_of(logs, as_of=d, window_start=start, params=params)
                f = f[(f.win_games > 0) & f.index.isin(tgt.index)]
                if len(f) < 20:
                    continue
                if kind == "market":
                    f = with_accolades(f, accolades, target_season)  # as in training
                p, lo, hi = predict(art, f)
                y = tgt.loc[f.index, "target"].to_numpy(dtype=float)
                w = tgt.loc[f.index, "weight"].to_numpy(dtype=float)
                rows.append(
                    {
                        "kind": kind,
                        "model_version": run.version,
                        "split": role,
                        "feature_season": fs,
                        "target_season": target_season,
                        "as_of": d.isoformat(),
                        "days_into_season": (d - start).days,
                        "n": int(len(f)),
                        "coverage": round(float(((y >= lo) & (y <= hi)).mean()), 3),
                        "mae": round(float(np.average(np.abs(y - p), weights=w)), 4),
                        "mean_width": round(float(np.mean(hi - lo)), 4),
                    }
                )
    return rows


def to_markdown(rows: list[dict]) -> str:
    out = []
    for kind in dict.fromkeys(r["kind"] for r in rows):
        sub = [r for r in rows if r["kind"] == kind]
        out.append(f"**{kind}** ({sub[0]['model_version']})\n")
        out.append("| Split | Feature season | Cutoff | Players | 80% coverage | MAE | Mean width |")
        out.append("|---|---|---|---|---|---|---|")
        for r in sub:
            out.append(
                f"| {r['split']} | {r['feature_season']} | {r['as_of']} | {r['n']} | "
                f"{r['coverage']:.2f} | {r['mae']:.3f} | {r['mean_width']:.3f} |"
            )
        out.append("")
    return "\n".join(out)
