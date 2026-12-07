"""League-level views: overview, teams, team rotation context and the off-season."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from valyou.api import queries
from valyou.api.deps import get_db
from valyou.api.responses import ok, records
from valyou.db import models as m
from valyou.valuation.service import ValuationUnavailable

router = APIRouter()


@router.get("/teams")
def teams(db: Session = Depends(get_db), season: str = Query(pattern=r"^\d{4}-\d{2}$")):
    rows = db.execute(
        select(m.TeamSeason.team_id, m.TeamSeason.tricode, m.TeamSeason.city, m.TeamSeason.name)
        .where(m.TeamSeason.season_id == season)
        .order_by(m.TeamSeason.tricode)
    ).all()
    return ok([{"id": r[0], "tricode": r[1], "name": f"{r[2]} {r[3]}"} for r in rows])


@router.get("/teams/{team_id}/context")
def team_context(
    team_id: int,
    db: Session = Depends(get_db),
    as_of: date = Query(),
    season: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
):
    from valyou.features.build import features_as_of
    from valyou.modeling.registry import predict
    from valyou.simulation.engine import SimulationError, team_rotation
    from valyou.valuation.service import get_context, resolve_season

    ctx = get_context(db)
    sid, as_of2, warns = resolve_season(ctx.bounds, as_of, season)
    try:
        rot, info = team_rotation(ctx.logs, team_id, as_of2, ctx.bounds.loc[sid, "start"].date())
    except SimulationError as exc:
        raise ValuationUnavailable(str(exc), "out_of_range") from exc
    feats = features_as_of(
        ctx.logs,
        as_of=as_of2,
        window_start=ctx.bounds.loc[sid, "start"].date(),
        params=ctx.params,
        player_ids=list(rot.index),
    ).reindex(rot.index)
    c, lo, hi = predict(ctx.cart, feats.fillna(feats.median(numeric_only=True)))
    names = dict(db.execute(select(m.Player.id, m.Player.name).where(m.Player.id.in_(list(rot.index)))).all())
    players_ = [
        {
            "player_id": int(pid),
            "name": names.get(pid),
            "mpg_share_of_240": float(rot.loc[pid, "mpg"]),
            "contribution": float(c[i]),
            "contribution_lo": float(lo[i]),
            "contribution_hi": float(hi[i]),
            "games": int(feats.loc[pid, "win_games"]) if pd.notna(feats.loc[pid, "win_games"]) else 0,
        }
        for i, pid in enumerate(rot.index)
    ]
    players_.sort(key=lambda d: -d["mpg_share_of_240"])
    tri = db.execute(
        select(m.TeamSeason.tricode).where(m.TeamSeason.team_id == team_id, m.TeamSeason.season_id == sid)
    ).scalar_one_or_none()
    return ok(
        {
            "team_id": team_id,
            "tricode": tri,
            "season": sid,
            "as_of": as_of2,
            "rotation": players_,
            "rotation_basis": info,
            "minutes_weighted_contribution": float(
                np.average(
                    [p["contribution"] for p in players_],
                    weights=[p["mpg_share_of_240"] for p in players_],
                )
            ),
            "warnings": warns,
        }
    )


# ---------------------------------------------------------------- overview
@router.get("/overview")
def overview(
    db: Session = Depends(get_db),
    season: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    as_of: date | None = None,
    min_games: int = Query(default=20, ge=0, le=82),
):
    snaps = queries.snapshot_dates(db)
    if snaps.empty:
        raise ValuationUnavailable("Valuation snapshots have not been built yet.", "no_snapshots")
    season = season or snaps.season_id.max()
    snap = queries.pick_snapshot(db, season, as_of)
    if snap is None:
        return ok({"season": season, "empty_reason": "No snapshot on or before this date."})
    df = queries.league_table(db, season, snap)
    eligible = df[df.games >= min_games]
    with_sal = eligible[eligible.salary.notna()]
    cols = [
        "player_id",
        "name",
        "team",
        "games",
        "minutes",
        "salary",
        "value",
        "value_lo",
        "value_hi",
        "surplus",
        "contribution",
        "market_estimate",
        "salary_quality_flag",
        "is_synthetic",
    ]
    season_dates = snaps[snaps.season_id == season].as_of.tolist()
    prev_dates = [d for d in season_dates if d < snap]
    changes = []
    if prev_dates:
        prev = queries.league_table(db, season, prev_dates[-1])[
            ["player_id", "value", "contribution", "games"]
        ].rename(columns={"value": "prev_value", "contribution": "prev_contribution", "games": "prev_games"})
        ch = eligible.merge(prev, on="player_id")
        ch["value_change"] = ch["value"] - ch["prev_value"]
        ch = ch.reindex(ch.value_change.abs().sort_values(ascending=False).index).head(10)
        changes = records(
            ch[
                [
                    "player_id",
                    "name",
                    "team",
                    "prev_value",
                    "value",
                    "value_change",
                    "games",
                    "prev_games",
                ]
            ]
        )
    pool = (
        db.execute(
            select(m.ValuationPool).where(m.ValuationPool.season_id == season, m.ValuationPool.as_of == snap)
        )
        .scalars()
        .first()
    )
    # Without reported salaries, compare value with the separate market model's estimate
    # instead. That gap is labeled as such and never called surplus.
    if len(with_sal):
        basis, compared, gap = "salary", with_sal, "surplus"
    else:
        basis, compared, gap = (
            "market_estimate",
            eligible[eligible.market_estimate.notna()],
            "value_vs_market",
        )
    compared = compared.assign(value_vs_market=compared.value - compared.market_estimate)
    cols = cols + ["value_vs_market"]
    return ok(
        {
            "season": season,
            "snapshot_as_of": snap,
            "previous_snapshot": prev_dates[-1] if prev_dates else None,
            "min_games": min_games,
            "pool_size": int(len(df)),
            "eligible": int(len(eligible)),
            "with_salary": int(len(with_sal)),
            "comparison_basis": basis,
            "scatter": records(compared[cols]),
            "favorable": records(compared.sort_values(gap, ascending=False)[cols].head(15)),
            "unfavorable": records(compared.sort_values(gap)[cols].head(15)),
            "recent_changes": changes,
            "salary_available": bool(len(with_sal)),
            "salary_note": None
            if len(with_sal)
            else "No reported salaries are loaded for this season, so it compares estimated value with the market model's estimate instead. Surplus needs a reported salary.",
            "budget": None
            if pool is None
            else {
                "budget": pool.budget,
                "basis": pool.budget_basis,
                "pool_size": pool.pool_size,
                "baseline": pool.baseline_salary,
                "replacement_level": pool.replacement_level,
            },
            "note": "Values are estimates for individual players against a fixed league pool; they are not additive across hypothetical scenarios.",
        }
    )


@router.get("/offseason")
def offseason(
    db: Session = Depends(get_db),
    season: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    team: str | None = Query(default=None, max_length=64),
    kind: str | None = Query(default=None, pattern="^(" + "|".join(queries.OFFSEASON_KINDS) + ")$"),
):
    return ok(queries.offseason(db, season, team, kind))
