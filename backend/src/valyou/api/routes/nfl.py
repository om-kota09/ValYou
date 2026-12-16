"""NFL routes under /api/v1/nfl: season overview, players, one player, and the methods page."""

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
from valyou.nfl.model import MARKET_POSITIONS, position_group
from valyou.nfl.reference import MIN_PLAYS, NFL_SALARY_CAP, STARTERS, VALUED_POSITIONS, scheduled_games
from valyou.nfl.sources import nfl_sources

router = APIRouter(prefix="/nfl", tags=["nfl"])

NOT_VALUED_REASON = (
    "Public play-by-play credits a play to the passer, the ball carrier and the targeted receiver only, "
    "so there is no per-player performance value for this position. The market estimate still applies."
)


def _latest_build(db: Session) -> m.NflBuild:
    b = db.execute(select(m.NflBuild).order_by(m.NflBuild.id.desc()).limit(1)).scalar_one_or_none()
    if b is None:
        raise HTTPException(
            status_code=409, detail="NFL data is not loaded on this server: run `valyou nfl-build`."
        )
    return b


@lru_cache(maxsize=32)
def _season_frame(build_id: int, season: int, _url: str) -> pd.DataFrame:
    from valyou.db.session import get_engine

    q = """
        SELECT s.gsis_id AS id, p.name, s.team, COALESCE(v.position, s.position) AS position, s.games, s.plays,
               s.offense_share, s.defense_share, s.offense_snaps, s.defense_snaps, s.st_snaps, s.cap_number,
               v.in_pool, v.epa_per_play, v.shrunk_epa_per_play, v.par, v.par_lo, v.par_hi,
               v.value, v.value_lo, v.value_hi, v.market_estimate, v.market_lo, v.market_hi
        FROM nfl_player_seasons s
        JOIN nfl_players p ON p.gsis_id = s.gsis_id
        LEFT JOIN nfl_valuations v ON v.gsis_id = s.gsis_id AND v.season = s.season AND v.build_id = :b
        WHERE s.season = :s
    """
    with get_engine().connect() as conn:
        df = pd.read_sql_query(text(q), conn, params={"b": int(build_id), "s": int(season)})
    df["in_pool"] = df.in_pool.fillna(0).astype(bool)
    df["surplus"] = np.where(df.in_pool & df.cap_number.notna(), df.value - df.cap_number, np.nan)
    df["snap_share"] = df[["offense_share", "defense_share"]].max(axis=1)
    df["group"] = position_group(df.position)
    df["name_key"] = df.name.map(name_key)  # folded once here so the list filter costs nothing per request
    return df


def _frame(db: Session, season: int) -> tuple[m.NflBuild, pd.DataFrame]:
    b = _latest_build(db)
    if not (2013 <= season <= b.latest_season):
        raise HTTPException(status_code=404, detail=f"No NFL data for {season}.")
    return b, _season_frame(b.id, season, str(db.get_bind().url))


@router.get("/meta")
def meta(db: Session = Depends(get_db)):
    b = db.execute(select(m.NflBuild).order_by(m.NflBuild.id.desc()).limit(1)).scalar_one_or_none()
    if b is None:
        return ok({"available": False, "reason": "NFL data is not loaded on this server."})
    counts = dict(
        db.execute(select(m.NflPlayerSeason.season, func.count()).group_by(m.NflPlayerSeason.season)).all()
    )
    return ok(
        {
            "available": True,
            "data_version": b.data_version,
            "built_at": b.created_at,
            "latest_season": b.latest_season,
            "latest_week": b.latest_week,
            "default_season": b.latest_season,
            "valued_positions": list(VALUED_POSITIONS),
            "position_groups": MARKET_POSITIONS,
            "seasons": [
                {
                    "season": s,
                    "players": counts.get(s, 0),
                    "salary_cap": NFL_SALARY_CAP.get(s),
                    "scheduled_games": scheduled_games(s),
                    "in_progress": s == b.latest_season and (b.latest_week or 0) < 18,
                }
                for s in sorted(counts)
            ],
        }
    )


@router.get("/overview")
def overview(db: Session = Depends(get_db), season: int | None = None):
    b = _latest_build(db)
    season = season or b.latest_season
    b, df = _frame(db, season)
    pool = df[df.in_pool]
    paid = pool[pool.cap_number.notna()]
    fits = [f for f in b.metrics.get("positions", []) if f.get("season") == season]
    cols = [
        "id",
        "name",
        "team",
        "position",
        "cap_number",
        "value",
        "value_lo",
        "value_hi",
        "surplus",
        "par",
        "market_estimate",
    ]
    return ok(
        {
            "season": season,
            "latest_week": b.latest_week if season == b.latest_season else None,
            "in_progress": season == b.latest_season and (b.latest_week or 0) < 18,
            "salary_cap": NFL_SALARY_CAP.get(season),
            "league_cap_spending": float(df.cap_number.sum()),
            "players": int(len(df)),
            "valued": int(len(pool)),
            "valued_with_cap": int(len(paid)),
            "valued_budget": float(sum(f["budget"] for f in fits)),
            "positions": [
                {
                    "position": f["position"],
                    "pool": f["pool"],
                    "budget": f["budget"],
                    "floor": f["floor"],
                    "mean_epa_per_play": f["mean_epa_per_play"],
                    "replacement_epa_per_play": f["replacement_epa_per_play"],
                    "starters": STARTERS[f["position"]],
                    "min_plays": MIN_PLAYS[f["position"]],
                }
                for f in fits
            ],
            "scatter": records(paid[cols]),
            "favorable": records(paid.sort_values("surplus", ascending=False)[cols].head(10)),
            "unfavorable": records(paid.sort_values("surplus")[cols].head(10)),
        }
    )


SORTS = {
    "value",
    "cap_number",
    "surplus",
    "market_estimate",
    "par",
    "epa_per_play",
    "games",
    "snap_share",
    "name",
}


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
    _, df = _frame(db, season)
    df = df[(df.games > 0) | (df.snap_share > 0) | df.cap_number.notna()]
    if position:
        df = df[df.group == position]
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
    df = df.sort_values(key, ascending=order == "asc", na_position="last")
    total = len(df)
    page_df = df.iloc[(page - 1) * page_size : page * page_size].drop(
        columns=["_k", "name_key"], errors="ignore"
    )
    return ok({"season": season, "total": total, "items": records(page_df)})


@router.get("/search")
def search(db: Session = Depends(get_db), q: str = Query(min_length=2, max_length=64)):
    b = _latest_build(db)
    return ok(rank_hits(q, _search_index(b.id, str(db.get_bind().url)), 12))


@lru_cache(maxsize=4)
def _search_index(build_id: int, _url: str) -> list[tuple[str, int | None, str, dict]]:
    """(name key, last season played, name, hit) for every NFL player in a build."""
    from valyou.db.session import get_engine

    with get_engine().connect() as conn:
        rows = conn.execute(
            select(
                m.NflPlayer.gsis_id,
                m.NflPlayer.name,
                m.NflPlayer.position,
                m.NflPlayer.latest_team,
                func.max(m.NflPlayerSeason.season),
            )
            .outerjoin(m.NflPlayerSeason, m.NflPlayerSeason.gsis_id == m.NflPlayer.gsis_id)
            .group_by(m.NflPlayer.gsis_id)
        ).all()
    return [
        (name_key(r[1]), r[4], r[1], {"id": r[0], "name": r[1], "position": r[2], "team": r[3]}) for r in rows
    ]


@router.get("/players/{gsis_id}")
def player(gsis_id: str, db: Session = Depends(get_db)):
    b = _latest_build(db)
    p = db.get(m.NflPlayer, gsis_id)
    if p is None:
        raise HTTPException(status_code=404, detail="No NFL player with that id.")
    seasons = db.execute(
        select(m.NflPlayerSeason, m.NflValuation)
        .outerjoin(
            m.NflValuation,
            (m.NflValuation.gsis_id == m.NflPlayerSeason.gsis_id)
            & (m.NflValuation.season == m.NflPlayerSeason.season)
            & (m.NflValuation.build_id == b.id),
        )
        .where(m.NflPlayerSeason.gsis_id == gsis_id)
        .order_by(m.NflPlayerSeason.season)
    ).all()
    rows = []
    for s, v in seasons:
        valued = bool(v and v.in_pool)
        rows.append(
            {
                "season": s.season,
                "team": s.team,
                "position": s.position,
                "games": s.games,
                "plays": s.plays,
                "epa": s.epa,
                "offense_share": s.offense_share,
                "defense_share": s.defense_share,
                "offense_snaps": s.offense_snaps,
                "defense_snaps": s.defense_snaps,
                "st_snaps": s.st_snaps,
                "cap_number": s.cap_number,
                "cap_share": s.cap_number / NFL_SALARY_CAP[s.season]
                if s.cap_number and s.season in NFL_SALARY_CAP
                else None,
                "stats": s.stats,
                "in_pool": valued,
                "epa_per_play": v.epa_per_play if v else None,
                "shrunk_epa_per_play": v.shrunk_epa_per_play if v else None,
                "par": v.par if v else None,
                "par_lo": v.par_lo if v else None,
                "par_hi": v.par_hi if v else None,
                "value": v.value if valued else None,
                "value_lo": v.value_lo if valued else None,
                "value_hi": v.value_hi if valued else None,
                "surplus": (v.value - s.cap_number) if valued and s.cap_number else None,
                "market_estimate": v.market_estimate if v else None,
                "market_lo": v.market_lo if v else None,
                "market_hi": v.market_hi if v else None,
            }
        )
    position = rows[-1]["position"] if rows else p.position
    return ok(
        {
            "id": p.gsis_id,
            "name": p.name,
            "position": position,
            "position_group": position_group(pd.Series([position])).iloc[0] if position else None,
            "birth_date": p.birth_date,
            "draft": {"year": p.draft_year, "round": p.draft_round, "pick": p.draft_pick}
            if p.draft_year
            else None,
            "latest_team": p.latest_team,
            "contract": p.contract,
            "valued_position": position in VALUED_POSITIONS,
            "not_valued_reason": None if position in VALUED_POSITIONS else NOT_VALUED_REASON,
            "latest_season": b.latest_season,
            "latest_week": b.latest_week,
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
            "latest_week": b.latest_week,
            "metrics": b.metrics,
            "rules": {
                "valued_positions": list(VALUED_POSITIONS),
                "starters": STARTERS,
                "min_plays": MIN_PLAYS,
                "salary_cap": NFL_SALARY_CAP,
            },
            "sources": [
                {
                    "key": k,
                    "title": s.title,
                    "homepage": s.homepage,
                    "license": s.license_note,
                    "files": len(s.files),
                }
                for k, s in nfl_sources(b.latest_season).items()
            ],
            "retrieved": b.sources,
        }
    )
