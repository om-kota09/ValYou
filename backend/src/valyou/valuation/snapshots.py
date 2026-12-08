"""Batch point-in-time valuations for every season and snapshot date.

For each (season, as_of) the reference pool, budget and PAR total are stored in
valuation_pools; per-player rows go to valuation_snapshots. Rows are immutable per
(model run, data version); re-running with the same versions is idempotent.
"""

from __future__ import annotations

import logging
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from valyou.db import models as m
from valyou.db.upsert import upsert
from valyou.features.accolades import with_accolades
from valyou.features.build import ShrinkageParams, features_as_of, season_bounds, snapshot_dates
from valyou.features.store import current_data_version, load_accolades, load_logs, load_salaries, load_seasons
from valyou.modeling.registry import get_or_fit_shrinkage, load_champion, predict
from valyou.valuation.budget import BudgetModel, fit_budget_model
from valyou.valuation.mapping import (
    DEFAULT_REPLACEMENT_LEVEL,
    MappingAssumptions,
    allocate,
    points_above_replacement,
    scheduled_games,
)

log = logging.getLogger(__name__)


def league_pace(logs: pd.DataFrame, season_id: str, as_of: date) -> float:
    t = logs[
        (logs.season_id == season_id)
        & (logs.game_type == "regular")
        & (logs.game_date <= pd.Timestamp(as_of))
        & logs.played.eq(1)
    ]
    g = t.drop_duplicates(["game_id", "team_id"])
    # A game still being filled in by the source can carry zero team minutes; it has no pace yet.
    g = g[g.team_minutes > 0]
    if g.empty:
        return 100.0
    return float((g.possessions_est * 48.0 / g.team_minutes).mean())


def team_games_for(logs: pd.DataFrame, season_id: str, as_of: date, season_end: date) -> int:
    """Scheduled games while the season is in progress; actual games once it is complete.

    ``season_end`` is the last game date in the data, which for the current season is
    yesterday, not the end of the season. A season only counts as complete once teams
    have played most of their schedule (2019-20 stopped at about 70 of 82 games).
    """
    scheduled = scheduled_games(season_id)
    if as_of >= season_end:
        t = logs[(logs.season_id == season_id) & (logs.game_type == "regular")]
        per_team = t.drop_duplicates(["game_id", "team_id"]).groupby("team_id").size()
        if len(per_team) and per_team.mean() >= 0.8 * scheduled:
            return int(round(per_team.mean()))
    return scheduled


def value_frame(
    feats: pd.DataFrame,
    contrib_art: dict,
    market_art: dict | None,
    a: MappingAssumptions,
    cap: float | None,
) -> pd.DataFrame:
    p, lo, hi = predict(contrib_art, feats)
    out = pd.DataFrame(index=feats.index)
    out["contribution"], out["contribution_lo"], out["contribution_hi"] = p, lo, hi
    out["expected_minutes"] = feats["mpg"].values
    out["expected_availability"] = feats["availability"].values
    out["par"] = points_above_replacement(p, feats["mpg"], feats["availability"], a)
    out["par_lo"] = points_above_replacement(lo, feats["mpg"], feats["availability"], a)
    out["par_hi"] = points_above_replacement(hi, feats["mpg"], feats["availability"], a)
    if market_art is not None and cap:
        mp, mlo, mhi = predict(market_art, feats)
        out["market_estimate"] = np.clip(mp, 0, 0.35) * cap
        out["market_lo"] = np.clip(mlo, 0, 0.35) * cap
        out["market_hi"] = np.clip(mhi, 0, 0.35) * cap
    else:
        out["market_estimate"] = out["market_lo"] = out["market_hi"] = np.nan
    return out


def build_snapshots(
    session: Session, *, seasons: list[str] | None = None, progress=lambda p, msg: None
) -> dict:
    data_version = current_data_version(session)
    logs = load_logs(session, data_version)
    params: ShrinkageParams = get_or_fit_shrinkage(logs, data_version)
    c = load_champion(session, "contribution")
    mk = load_champion(session, "market")
    if c is None:
        raise RuntimeError("no promoted contribution model")
    crun, cart = c
    mart = mk[1] if mk else None
    salaries = load_salaries(session)
    accolades = load_accolades(session)
    season_tbl = load_seasons(session)
    caps = dict(zip(season_tbl.season_id, season_tbl.salary_cap, strict=True))
    bounds = season_bounds(logs)
    budget_model: BudgetModel = fit_budget_model(logs, salaries, caps, bounds)
    todo = seasons or list(bounds.index)
    # Replace rows for this (model run, data version) only; older versions are kept.
    session.execute(
        delete(m.ValuationSnapshot).where(
            m.ValuationSnapshot.model_run_id == crun.id,
            m.ValuationSnapshot.data_version == data_version,
            m.ValuationSnapshot.season_id.in_(todo),
        )
    )
    session.execute(
        delete(m.ValuationPool).where(
            m.ValuationPool.model_run_id == crun.id,
            m.ValuationPool.data_version == data_version,
            m.ValuationPool.season_id.in_(todo),
        )
    )
    n_rows = 0
    for i, sid in enumerate(todo):
        progress(i / len(todo), f"season {sid}")
        s_start, s_end = bounds.loc[sid, "start"].date(), bounds.loc[sid, "end"].date()
        sal = (
            salaries[salaries.season_id == sid].drop_duplicates("player_id").set_index("player_id")["amount"]
        )
        for d in snapshot_dates(bounds, sid):
            feats = features_as_of(logs, as_of=d, window_start=s_start, params=params)
            feats = feats[feats.win_games > 0]  # reference pool: played this season through d
            feats = with_accolades(feats, accolades, sid)
            if feats.empty:
                continue
            budget, basis, baseline = budget_model.for_season(sid)
            a = MappingAssumptions(
                replacement_level=DEFAULT_REPLACEMENT_LEVEL,
                budget=budget,
                budget_basis=basis,
                baseline_salary=baseline,
                pace=league_pace(logs, sid, d),
                team_games=team_games_for(logs, sid, d, s_end),
            )
            vf = value_frame(feats, cart, mart, a, caps.get(sid))
            vf["value"] = allocate(vf["par"].values, a)
            total_pos = float(np.maximum(vf["par"], 0).sum())
            # Interval: move one player's contribution to its bound, pool held fixed.
            resid = a.budget - len(vf) * a.baseline_salary
            vf["value_lo"] = a.baseline_salary + resid * np.maximum(vf["par_lo"], 0) / total_pos
            vf["value_hi"] = a.baseline_salary + resid * np.maximum(vf["par_hi"], 0) / total_pos
            session.add(
                m.ValuationPool(
                    season_id=sid,
                    as_of=d,
                    model_run_id=crun.id,
                    data_version=data_version,
                    pool_size=int(len(vf)),
                    total_positive_par=total_pos,
                    budget=a.budget,
                    budget_basis=a.budget_basis,
                    baseline_salary=a.baseline_salary,
                    replacement_level=a.replacement_level,
                    pace=a.pace,
                    team_games=a.team_games,
                    assumptions={
                        **a.to_dict(),
                        "budget_detail": budget_model.detail(sid),
                        "pool_definition": "players with >=1 played regular-season game in the season through as_of",
                    },
                )
            )
            rows = []
            for pid, r in vf.iterrows():
                f = feats.loc[pid]
                rows.append(
                    {
                        "player_id": int(pid),
                        "season_id": sid,
                        "as_of": d,
                        "model_run_id": crun.id,
                        "data_version": data_version,
                        "team_id": None if pd.isna(f.team_id) else int(f.team_id),
                        "games": int(f.win_games),
                        "minutes": float(f.win_minutes),
                        "contribution": r.contribution,
                        "contribution_lo": r.contribution_lo,
                        "contribution_hi": r.contribution_hi,
                        "expected_minutes": r.expected_minutes,
                        "expected_availability": r.expected_availability,
                        "value": r.value,
                        "value_lo": r.value_lo,
                        "value_hi": r.value_hi,
                        "market_estimate": r.market_estimate,
                        "market_lo": r.market_lo,
                        "market_hi": r.market_hi,
                        "salary": sal.get(pid),
                    }
                )
            n_rows += upsert(
                session,
                m.ValuationSnapshot.__table__,
                rows,
                ["player_id", "as_of", "model_run_id", "data_version"],
            )
        session.commit()
    progress(1.0, "done")
    return {"rows": n_rows, "seasons": todo, "model_run_id": crun.id, "data_version": data_version}


def latest_pool(
    session: Session, season_id: str, as_of: date, model_run_id: int, data_version: str
) -> m.ValuationPool | None:
    q = (
        select(m.ValuationPool)
        .where(
            m.ValuationPool.season_id == season_id,
            m.ValuationPool.as_of <= as_of,
            m.ValuationPool.model_run_id == model_run_id,
            m.ValuationPool.data_version == data_version,
        )
        .order_by(m.ValuationPool.as_of.desc())
        .limit(1)
    )
    return session.execute(q).scalar_one_or_none()
