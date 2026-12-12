"""Player list, search, profile, valuation, history, game logs and comparisons."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from valyou.api import queries
from valyou.api.deps import get_db
from valyou.api.responses import ok, records
from valyou.db import models as m
from valyou.features.windows import WINDOW_KINDS
from valyou.valuation.service import ValuationUnavailable, valuation

router = APIRouter()


@router.get("/players")
def players(
    db: Session = Depends(get_db),
    season: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    as_of: date | None = None,
    q: str | None = Query(default=None, max_length=64),
    team: str | None = Query(default=None, max_length=3),
    role: str | None = Query(default=None, pattern="^(starter|rotation|bench|fringe)$"),
    min_games: int = Query(default=0, ge=0, le=82),
    has_salary: bool | None = None,
    sort: str = Query(
        default="value",
        pattern="^(value|salary|surplus|value_vs_market|minutes|uncertainty|contribution|market|name|games)$",
    ),
    order: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1, le=1000),
    page_size: int = Query(default=25, ge=1, le=100),
):
    snaps = queries.snapshot_dates(db)
    if snaps.empty:
        raise ValuationUnavailable("Valuation snapshots have not been built yet.", "no_snapshots")
    season = season or snaps.season_id.max()
    snap = queries.pick_snapshot(db, season, as_of)
    if snap is None:
        return ok(
            {
                "season": season,
                "as_of": as_of,
                "total": 0,
                "items": [],
                "empty_reason": "No valuation snapshot on or before this date for this season.",
            }
        )
    df = queries.league_table(db, season, snap)
    total_pool = len(df)
    salary_available = bool(df.salary.notna().any())
    df = queries.filter_sort(
        df, q=q, team=team, role=role, min_games=min_games, has_salary=has_salary, sort=sort, order=order
    )
    total = len(df)
    page_df = df.iloc[(page - 1) * page_size : page * page_size]
    reason = None
    if total == 0:
        reason = "No players match these filters." if total_pool else "No data for this snapshot."
    return ok(
        {
            "season": season,
            "snapshot_as_of": snap,
            "total": total,
            "pool_size": total_pool,
            "salary_available": salary_available,
            "page": page,
            "page_size": page_size,
            "items": records(page_df.drop(columns=["name_key"])),
            "empty_reason": reason,
        }
    )


@router.get("/players/search")
def search(
    db: Session = Depends(get_db),
    q: str = Query(min_length=1, max_length=64),
    limit: int = Query(default=10, ge=1, le=25),
):
    from valyou.api.search import rank_hits
    from valyou.ingest.normalize import name_key

    k = name_key(q)
    if not k:
        return ok([])
    # name_key keeps only letters, digits and spaces, so the LIKE pattern has no wildcards in it.
    rows = db.execute(
        select(
            m.Player.id,
            m.Player.name,
            m.Player.first_season,
            m.Player.last_season,
            m.Player.is_synthetic,
            m.Player.name_key,
        ).where(m.Player.name_key.like(f"%{k}%"))
    ).all()
    hits = [
        (
            r[5] or "",
            r[3],
            r[1],
            {"id": r[0], "name": r[1], "first_season": r[2], "last_season": r[3], "is_synthetic": r[4]},
        )
        for r in rows
    ]
    return ok(rank_hits(q, hits, limit))


def _photo(db: Session, player_id: int) -> dict | None:
    ph = db.get(m.PlayerPhoto, player_id)
    if ph is None:
        return None
    return {
        "url": ph.thumb_url,
        "file_page": ph.file_page,
        "artist": ph.artist,
        "license": ph.license,
        "license_url": ph.license_url,
    }


@router.get("/players/{player_id}")
def player(player_id: int, db: Session = Depends(get_db)):
    p = db.get(m.Player, player_id)
    if p is None:
        raise HTTPException(404, "Player not found.")
    seasons = db.execute(
        text(
            "SELECT l.season_id, ts.tricode, COUNT(*) FILTER (WHERE l.status='played') AS gp FROM player_game_logs l LEFT JOIN team_seasons ts ON ts.team_id=l.team_id AND ts.season_id=l.season_id WHERE l.player_id=:p AND l.game_type='regular' GROUP BY l.season_id, ts.tricode ORDER BY l.season_id"
        ),
        {"p": player_id},
    ).all()
    salaries = db.execute(
        select(
            m.SalaryRecord.season_id,
            m.SalaryRecord.amount,
            m.SalaryRecord.basis,
            m.SalaryRecord.team_label,
            m.SalaryRecord.quality_flag,
            m.SalaryRecord.source_key,
        )
        .where(m.SalaryRecord.player_id == player_id)
        .order_by(m.SalaryRecord.season_id)
    ).all()
    return ok(
        {
            "id": p.id,
            "name": p.name,
            "nba_person_id": p.nba_person_id,
            "position": p.position,
            "is_synthetic": p.is_synthetic,
            "first_season": p.first_season,
            "last_season": p.last_season,
            "seasons": [{"season": r[0], "team": r[1], "games": r[2]} for r in seasons],
            "photo": _photo(db, player_id),
            "upcoming": queries.upcoming_for_player(db, player_id),
            "salaries": [
                {
                    "season": r[0],
                    "amount": r[1],
                    "basis": r[2],
                    "team_label": r[3],
                    "quality_flag": r[4],
                    "source": r[5],
                }
                for r in salaries
            ],
        }
    )


@router.get("/players/{player_id}/valuation")
def player_valuation(
    player_id: int,
    db: Session = Depends(get_db),
    as_of: date | None = None,
    window: str = Query(default="season_to_date", pattern="^(" + "|".join(WINDOW_KINDS) + ")$"),
    start: date | None = None,
    end: date | None = None,
    season: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    include_playoffs: bool = False,
):
    if as_of is None:
        latest = db.execute(select(func.max(m.Game.game_date))).scalar_one_or_none()
        if season:
            se = db.get(m.Season, season)
            as_of = se.regular_season_end if se and se.regular_season_end else latest
        else:
            as_of = latest
    return ok(
        valuation(
            db,
            player_id,
            as_of=as_of,
            window=window,
            start=start,
            end=end,
            season_id=season,
            include_playoffs=include_playoffs,
        )
    )


@router.get("/players/{player_id}/history")
def history(player_id: int, db: Session = Depends(get_db)):
    if db.get(m.Player, player_id) is None:
        raise HTTPException(404, "Player not found.")
    df = queries.player_history(db, player_id)
    return ok(
        {
            "player_id": player_id,
            "points": records(df),
            "note": "Each point is a stored point-in-time estimate (season-to-date evidence at that date). Gaps between seasons are not interpolated.",
        }
    )


@router.get("/players/{player_id}/game-logs")
def game_logs(
    player_id: int,
    db: Session = Depends(get_db),
    season: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
):
    q = (
        select(m.PlayerGameLog, m.TeamGameLog.opponent_team_id)
        .join(
            m.TeamGameLog,
            (m.TeamGameLog.game_id == m.PlayerGameLog.game_id)
            & (m.TeamGameLog.team_id == m.PlayerGameLog.team_id),
            isouter=True,
        )
        .where(m.PlayerGameLog.player_id == player_id)
    )
    if season:
        q = q.where(m.PlayerGameLog.season_id == season)
    total = db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
    rows = db.execute(
        q.order_by(m.PlayerGameLog.game_date.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    tri = dict(db.execute(select(m.Team.id, m.Team.tricode)).all())
    items = []
    for g, opp in rows:
        items.append(
            {
                "game_id": g.game_id,
                "date": g.game_date,
                "season": g.season_id,
                "game_type": g.game_type,
                "team": tri.get(g.team_id),
                "opponent": tri.get(opp),
                "status": g.status,
                "started": g.started,
                "minutes": g.minutes,
                "pts": g.pts,
                "fgm": g.fgm,
                "fga": g.fga,
                "fg3m": g.fg3m,
                "fg3a": g.fg3a,
                "ftm": g.ftm,
                "fta": g.fta,
                "reb": None if g.oreb is None else (g.oreb or 0) + (g.dreb or 0),
                "ast": g.ast,
                "stl": g.stl,
                "blk": g.blk,
                "tov": g.tov,
                "plus_minus": g.plus_minus,
            }
        )
    return ok(
        {
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": items,
            "status_legend": {
                "played": "Played",
                "dnp_coach": "Did not play (coach's decision)",
                "out_injury_illness": "Out (reported injury/illness)",
                "out_rest": "Out (rest)",
                "out_personal": "Out (personal)",
                "out_suspension": "Out (suspension)",
                "out_other": "Out (other/not with team)",
                "dnp_unspecified": "Did not play (reason not given)",
            },
        }
    )


# ---------------------------------------------------------------- comparisons
@router.get("/comparisons")
def comparisons(
    db: Session = Depends(get_db),
    ids: str = Query(pattern=r"^\d+(,\d+){1,3}$"),
    as_of: date | None = None,
    season: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    window: str = Query(default="season_to_date", pattern="^(" + "|".join(WINDOW_KINDS) + ")$"),
    start: date | None = None,
    end: date | None = None,
):
    pids = [int(x) for x in ids.split(",")]
    if len(set(pids)) != len(pids):
        raise HTTPException(422, "Duplicate players in comparison.")
    if as_of is None:
        se = db.get(m.Season, season) if season else None
        as_of = se.regular_season_end if se else db.execute(select(func.max(m.Game.game_date))).scalar_one()
    out = []
    for pid in pids:
        try:
            v = valuation(db, pid, as_of=as_of, window=window, start=start, end=end, season_id=season)
            v.pop("comparables", None)
            v.pop("missing_signals", None)
            out.append({"player_id": pid, "ok": True, "valuation": v})
        except ValuationUnavailable as exc:
            p = db.get(m.Player, pid)
            out.append({"player_id": pid, "ok": False, "name": p.name if p else None, "reason": exc.reason})
    versions = {tuple(sorted(o["valuation"]["model_versions"].items())) for o in out if o["ok"]}
    return ok(
        {
            "as_of": as_of,
            "season": season,
            "window": window,
            "aligned_model_versions": len(versions) <= 1,
            "players": out,
        }
    )
