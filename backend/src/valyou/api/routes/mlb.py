"""MLB routes under /api/v1/mlb: season overview, players, one player, and the methods page."""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from valyou.api.deps import get_db
from valyou.api.responses import ok, records
from valyou.api.search import rank_hits
from valyou.db import models as m
from valyou.ingest.normalize import name_key
from valyou.mlb.model import MARKET_GROUPS
from valyou.mlb.reference import (
    FIRST_SEASON,
    MIN_BF,
    MIN_PA,
    SALARY_NOTES,
    STARTERS,
    VALUED_POSITIONS,
    dh_starters,
    display_team,
)
from valyou.mlb.sources import RETROSHEET_NOTICE, mlb_sources

router = APIRouter(prefix="/mlb", tags=["mlb"])


def _latest_build(db: Session) -> m.MlbBuild:
    b = db.execute(select(m.MlbBuild).order_by(m.MlbBuild.id.desc()).limit(1)).scalar_one_or_none()
    if b is None:
        raise HTTPException(
            status_code=409, detail="MLB data is not loaded on this server: run `valyou mlb-build`."
        )
    return b


@lru_cache(maxsize=32)
def _season_frame(build_id: int, season: int, _url: str) -> pd.DataFrame:
    """One row per player for a season: playing time, pay, summed value over his jobs, market."""
    from valyou.db.session import get_engine

    with get_engine().connect() as conn:
        ps = pd.read_sql_query(
            text(
                """
                SELECT s.retro_id AS id, p.name, s.team, s.position, s.role, s.games, s.pa, s.bf,
                       s.runs_bat, s.runs_pit, s.salary,
                       k.market_group, k.market_estimate, k.market_lo, k.market_hi
                FROM mlb_player_seasons s
                JOIN mlb_players p ON p.retro_id = s.retro_id
                LEFT JOIN mlb_market k ON k.retro_id = s.retro_id AND k.season = s.season AND k.build_id = :b
                WHERE s.season = :s
                """
            ),
            conn,
            params={"b": int(build_id), "s": int(season)},
        )
        v = pd.read_sql_query(
            text(
                "SELECT retro_id AS id, valued_as, opportunities, shrunk_runs_per_pa, rar, rar_lo, rar_hi, "
                "value, value_lo, value_hi FROM mlb_valuations WHERE build_id = :b AND season = :s"
            ),
            conn,
            params={"b": int(build_id), "s": int(season)},
        )
    if len(v):
        main = v.sort_values("opportunities").groupby("id").last()
        agg = v.groupby("id")[["rar", "rar_lo", "rar_hi", "value", "value_lo", "value_hi"]].sum()
        agg["valued_as"] = v.groupby("id").valued_as.apply(lambda s: "+".join(sorted(s, key=_job_order)))
        agg["runs_per_pa"] = main.shrunk_runs_per_pa
        ps = ps.merge(agg, left_on="id", right_index=True, how="left")
    else:
        for c in ("rar", "rar_lo", "rar_hi", "value", "value_lo", "value_hi", "valued_as", "runs_per_pa"):
            ps[c] = np.nan
    ps["team"] = ps.team.map(display_team)
    ps["in_pool"] = ps.value.notna()
    ps["surplus"] = np.where(ps.in_pool & ps.salary.notna(), ps.value - ps.salary, np.nan)
    ps["group"] = ps.market_group.fillna(ps.position)
    ps["label"] = ps.valued_as.fillna(ps.group)
    ps["name_key"] = ps.name.map(name_key)  # folded once here so the list filter costs nothing per request
    return ps


def _job_order(job: str) -> int:
    return list(VALUED_POSITIONS).index(job) if job in VALUED_POSITIONS else 99


def _frame(db: Session, season: int) -> tuple[m.MlbBuild, pd.DataFrame]:
    b = _latest_build(db)
    if not (FIRST_SEASON <= season <= b.latest_season):
        raise HTTPException(status_code=404, detail=f"No MLB data for {season}.")
    return b, _season_frame(b.id, season, str(db.get_bind().url))


def _salary_known(b: m.MlbBuild, season: int) -> bool:
    return b.last_salary_season is not None and season <= b.last_salary_season


@router.get("/meta")
def meta(db: Session = Depends(get_db)):
    b = db.execute(select(m.MlbBuild).order_by(m.MlbBuild.id.desc()).limit(1)).scalar_one_or_none()
    if b is None:
        return ok({"available": False, "reason": "MLB data is not loaded on this server."})
    counts = dict(
        db.execute(select(m.MlbPlayerSeason.season, func.count()).group_by(m.MlbPlayerSeason.season)).all()
    )
    payroll = b.metrics.get("payroll", {})
    return ok(
        {
            "available": True,
            "data_version": b.data_version,
            "built_at": b.created_at,
            "latest_season": b.latest_season,
            "last_salary_season": b.last_salary_season,
            "default_season": b.latest_season,
            "valued_positions": list(VALUED_POSITIONS),
            "position_groups": MARKET_GROUPS,
            "seasons": [
                {
                    "season": s,
                    "players": counts.get(s, 0),
                    "payroll": payroll.get(str(s)),
                    "salary_known": _salary_known(b, s),
                }
                for s in sorted(counts)
            ],
        }
    )


COLS = [
    "id",
    "name",
    "team",
    "label",
    "salary",
    "value",
    "value_lo",
    "value_hi",
    "surplus",
    "rar",
    "market_estimate",
]


@router.get("/overview")
def overview(db: Session = Depends(get_db), season: int | None = None):
    b = _latest_build(db)
    season = season or b.latest_season
    b, df = _frame(db, season)
    pool = df[df.in_pool]
    paid = pool[pool.salary.notna()]
    fits = [f for f in b.metrics.get("positions", []) if f.get("season") == season]
    known = _salary_known(b, season)
    # Without salaries the comparison is with the market estimate.
    basis = "salary" if known else "market_estimate"
    shown = paid if known else pool[pool.market_estimate.notna()]
    gap = shown.value - (shown.salary if known else shown.market_estimate)
    shown = shown.assign(gap=gap)
    cols = [*COLS, "gap"]
    return ok(
        {
            "season": season,
            "salary_known": known,
            "comparison_basis": basis,
            "last_salary_season": b.last_salary_season,
            "payroll": b.metrics.get("payroll", {}).get(str(season)),
            "players": int(len(df)),
            "valued": int(len(pool)),
            "valued_with_salary": int(len(paid)),
            "valued_budget": float(sum(f["budget"] for f in fits)),
            "positions": [
                {
                    "position": f["position"],
                    "pool": f["pool"],
                    "budget": f["budget"],
                    "floor": f["floor"],
                    "mean_runs_per_pa": f["mean_runs_per_pa"],
                    "replacement_runs_per_pa": f["replacement_runs_per_pa"],
                    "starters": dh_starters(season) if f["position"] == "DH" else STARTERS[f["position"]],
                    "budget_basis": f.get("budget_basis"),
                }
                for f in fits
            ],
            "scatter": records(shown[cols]),
            "favorable": records(shown.sort_values("gap", ascending=False)[cols].head(10)),
            "unfavorable": records(shown.sort_values("gap")[cols].head(10)),
        }
    )


SORTS = {"value", "salary", "surplus", "market_estimate", "rar", "runs_per_pa", "games", "pa", "bf", "name"}


@router.get("/players")
def players(
    db: Session = Depends(get_db),
    season: int | None = None,
    position: str | None = Query(None, max_length=8),
    q: str | None = Query(None, max_length=64),
    valued_only: bool = False,
    sort: str = "value",
    order: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    b = _latest_build(db)
    season = season or b.latest_season
    b, df = _frame(db, season)
    known = _salary_known(b, season)
    if position:
        df = df[(df.group == position) | df.valued_as.fillna("").str.split("+").map(lambda j: position in j)]
    if q:
        df = df[df.name_key.str.contains(name_key(q), regex=False)]
    if valued_only:
        df = df[df.in_pool]
    if sort not in SORTS:
        sort = "value"
    key = sort
    if sort == "value":  # players without a performance value sort by their market estimate
        df = df.assign(_k=df.value.fillna(df.market_estimate))
        key = "_k"
    elif sort == "surplus" and not known:  # no salaries: sort by the overview's worth-minus-typical gap
        df = df.assign(_k=df.value - df.market_estimate)
        key = "_k"
    df = df.sort_values(key, ascending=order == "asc", na_position="last")
    total = len(df)
    page_df = df.iloc[(page - 1) * page_size : page * page_size].drop(
        columns=["_k", "name_key"], errors="ignore"
    )
    return ok({"season": season, "salary_known": known, "total": total, "items": records(page_df)})


@router.get("/search")
def search(db: Session = Depends(get_db), q: str = Query(min_length=2, max_length=64)):
    b = _latest_build(db)
    return ok(rank_hits(q, _search_index(b.id, str(db.get_bind().url)), 12))


@lru_cache(maxsize=4)
def _search_index(build_id: int, _url: str) -> list[tuple[str, int | None, str, dict]]:
    """(name key, last season played, name, hit) for every MLB player in a build."""
    from valyou.db.session import get_engine

    with get_engine().connect() as conn:
        rows = conn.execute(
            select(
                m.MlbPlayer.retro_id,
                m.MlbPlayer.name,
                m.MlbPlayer.position,
                m.MlbPlayer.role,
                m.MlbPlayer.latest_team,
                func.max(m.MlbPlayerSeason.season),
            )
            .outerjoin(m.MlbPlayerSeason, m.MlbPlayerSeason.retro_id == m.MlbPlayer.retro_id)
            .group_by(m.MlbPlayer.retro_id)
        ).all()
    return [
        (
            name_key(r[1]),
            r[5],
            r[1],
            {"id": r[0], "name": r[1], "position": r[2] or r[3], "team": display_team(r[4])},
        )
        for r in rows
    ]


@router.get("/players/{retro_id}")
def player(retro_id: str, db: Session = Depends(get_db)):
    b = _latest_build(db)
    p = db.get(m.MlbPlayer, retro_id)
    if p is None:
        raise HTTPException(status_code=404, detail="No MLB player with that id.")
    seasons = db.execute(
        select(m.MlbPlayerSeason)
        .where(m.MlbPlayerSeason.retro_id == retro_id)
        .order_by(m.MlbPlayerSeason.season)
    ).scalars()
    vals: dict[int, list[m.MlbValuation]] = {}
    for v in db.execute(
        select(m.MlbValuation).where(
            (m.MlbValuation.retro_id == retro_id) & (m.MlbValuation.build_id == b.id)
        )
    ).scalars():
        vals.setdefault(v.season, []).append(v)
    market = {
        k.season: k
        for k in db.execute(
            select(m.MlbMarket).where((m.MlbMarket.retro_id == retro_id) & (m.MlbMarket.build_id == b.id))
        ).scalars()
    }
    rows = []
    for s in seasons:
        jobs = sorted(vals.get(s.season, []), key=lambda v: _job_order(v.valued_as))
        k = market.get(s.season)
        value = sum(v.value for v in jobs) if jobs else None
        rows.append(
            {
                "season": s.season,
                "team": display_team(s.team),
                "teams": [display_team(t) for t in s.teams or []],
                "position": s.position,
                "role": s.role,
                "games": s.games,
                "pa": s.pa,
                "bf": s.bf,
                "runs_bat": s.runs_bat,
                "runs_pit": s.runs_pit,
                "salary": s.salary,
                "salary_known": _salary_known(b, s.season),
                "salary_note": SALARY_NOTES.get((retro_id, s.season)),
                "games_by_position": s.games_by_position,
                "stats": s.stats,
                "in_pool": bool(jobs),
                "jobs": [
                    {
                        "valued_as": v.valued_as,
                        "opportunities": v.opportunities,
                        "runs_per_pa": v.runs_per_pa,
                        "shrunk_runs_per_pa": v.shrunk_runs_per_pa,
                        "rar": v.rar,
                        "rar_lo": v.rar_lo,
                        "rar_hi": v.rar_hi,
                        "value": v.value,
                        "value_lo": v.value_lo,
                        "value_hi": v.value_hi,
                    }
                    for v in jobs
                ],
                "rar": sum(v.rar for v in jobs) if jobs else None,
                "value": value,
                "value_lo": sum(v.value_lo for v in jobs) if jobs else None,
                "value_hi": sum(v.value_hi for v in jobs) if jobs else None,
                "surplus": (value - s.salary) if value is not None and s.salary else None,
                "market_estimate": k.market_estimate if k else None,
                "market_lo": k.market_lo if k else None,
                "market_hi": k.market_hi if k else None,
            }
        )
    last = rows[-1] if rows else None
    return ok(
        {
            "id": p.retro_id,
            "name": p.name,
            "position": p.position,
            "role": p.role,
            "birth_date": p.birth_date,
            "debut_season": p.debut_season,
            "latest_team": display_team(p.latest_team),
            "mlbam_id": p.mlbam_id,
            "bbref_id": p.bbref_id,
            "latest_season": b.latest_season,
            "last_salary_season": b.last_salary_season,
            "not_valued_reason": None
            if last is None or last["in_pool"]
            else f"Fewer than {MIN_PA} plate appearances or {min(MIN_BF.values())} batters faced in {last['season']}, "
            "too few to value; the market estimate still applies.",
            "seasons": rows,
        }
    )


@router.get("/models")
def models(db: Session = Depends(get_db)):
    b = _latest_build(db)
    return ok(
        {
            "data_version": b.data_version,
            "built_at": b.created_at,
            "latest_season": b.latest_season,
            "last_salary_season": b.last_salary_season,
            "metrics": b.metrics,
            "rules": {
                "valued_positions": list(VALUED_POSITIONS),
                "starters": {**STARTERS, "DH": "15 before 2022, 30 after"},
                "min_pa": MIN_PA,
                "min_bf": MIN_BF,
            },
            "notice": RETROSHEET_NOTICE,
            "sources": [
                {
                    "key": k,
                    "title": s.title,
                    "homepage": s.homepage,
                    "license": s.license_note,
                    "files": len(s.files),
                }
                for k, s in mlb_sources(b.latest_season).items()
            ],
            "retrieved": b.sources,
        }
    )
