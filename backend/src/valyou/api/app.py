"""ValYou HTTP API (FastAPI)."""

from __future__ import annotations

import logging
import math
import threading
from contextlib import asynccontextmanager
from datetime import date

import numpy as np
import pandas as pd
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from valyou import __version__
from valyou.api import queries
from valyou.api.deps import get_db, require_admin
from valyou.config import get_settings
from valyou.db import models as m
from valyou.features.build import FEATURE_DEFINITIONS, UNAVAILABLE_CONCEPTS
from valyou.features.store import current_data_version
from valyou.features.windows import WINDOW_KINDS
from valyou.ingest import csv_import
from valyou.ingest.sources import SOURCES
from valyou.jobs.queue import enqueue, hash_token, request_cancel
from valyou.modeling.registry import champion, promote_run, rollback
from valyou.valuation.mapping import DEFAULT_REPLACEMENT_LEVEL
from valyou.valuation.service import ValuationUnavailable, valuation

log = logging.getLogger("valyou.api")


def clean(obj):
    """JSON-safe: NaN/inf -> None, numpy scalars -> Python."""
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    if obj is pd.NaT:
        return None
    if isinstance(obj, pd.Timestamp):
        return obj.date().isoformat()
    return obj


def ok(payload) -> JSONResponse:
    return JSONResponse(jsonable_encoder(clean(payload)))


def records(df: pd.DataFrame) -> list[dict]:
    return clean(df.replace({np.nan: None}).to_dict("records"))


class SimulationRequest(BaseModel):
    player_id: int
    as_of: date
    season: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    team_id: int | None = None
    projected_mpg: float = Field(ge=0, le=48)
    availability: float | None = Field(default=None, ge=0, le=1)
    draws: int = Field(default=1000, ge=100)
    seed: int = Field(default=7, ge=0, le=2**31 - 1)
    displacement: str = Field(default="proportional", pattern="^(proportional|lowest_rated_first)$")
    preference: str = Field(default="balanced", pattern="^(contending|balanced|development)$")
    replacement_level: float | None = Field(default=None, ge=-6, le=2)


class TrainRequest(BaseModel):
    kinds: list[str] = Field(default_factory=lambda: ["contribution", "market"])
    promote: bool = False


_warmed = threading.Event()


def warm_caches() -> None:
    """Populate the process caches used by valuation requests. Failures are logged, never raised."""
    from valyou.db.session import session_scope
    from valyou.valuation.service import _season_matrix, get_context

    try:
        with session_scope() as s:
            ctx = get_context(s)
            _season_matrix(ctx.data_version)
        log.info("caches warmed")
    except Exception as exc:  # noqa: BLE001 - warm-up is best effort (e.g. before first ingest)
        log.info("cache warm-up skipped: %s", exc)
    finally:
        _warmed.set()


@asynccontextmanager
async def _lifespan(_: FastAPI):
    if get_settings().warm_caches:
        threading.Thread(target=warm_caches, name="warm-caches", daemon=True).start()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ValYou API",
        version=__version__,
        description="NBA player valuation. Estimates, not ground truth.",
        lifespan=_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Admin-Token", "X-Job-Token"],
    )

    @app.exception_handler(ValuationUnavailable)
    async def _unavail(_: Request, exc: ValuationUnavailable):
        status = (
            404 if exc.code == "not_found" else 422 if exc.code in ("bad_window", "out_of_range") else 409
        )
        return JSONResponse(status_code=status, content={"detail": exc.reason, "code": exc.code})

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse(
            status_code=500, content={"detail": "Internal error. See server logs.", "code": "internal"}
        )

    api = "/api/v1"

    # ---------------------------------------------------------------- health
    @app.get(f"{api}/health/warm")
    def warm():
        """200 once the warm-up has finished (or was skipped), so a host can hold traffic until then."""
        if _warmed.is_set() or not get_settings().warm_caches:
            return {"warm": True}
        raise HTTPException(503, "warming caches")

    @app.get(f"{api}/health/live")
    def live():
        return {"status": "ok"}

    @app.get(f"{api}/health/ready")
    def ready(db: Session = Depends(get_db)):
        checks = {}
        try:
            db.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as exc:  # pragma: no cover
            checks["database"] = f"error: {type(exc).__name__}"
        dv = current_data_version(db)
        checks["data"] = "ok" if dv else "no successful ingestion"
        checks["model"] = "ok" if champion(db, "contribution") else "no promoted contribution model"
        snaps = queries.snapshot_dates(db)
        checks["snapshots"] = "ok" if not snaps.empty else "not built"
        ready_ = all(v == "ok" for v in checks.values())
        return JSONResponse(status_code=200 if ready_ else 503, content={"ready": ready_, "checks": checks})

    # ---------------------------------------------------------------- meta
    @app.get(f"{api}/meta")
    def meta(db: Session = Depends(get_db)):
        snaps = queries.snapshot_dates(db)
        seasons = []
        for sid, g in snaps.groupby("season_id"):
            se = db.get(m.Season, sid)
            seasons.append(
                {
                    "id": sid,
                    "start": se.regular_season_start if se else None,
                    "end": se.regular_season_end if se else None,
                    "snapshot_dates": [d.isoformat() for d in g.as_of],
                    "has_salary": bool(
                        db.execute(
                            select(func.count())
                            .select_from(m.SalaryRecord)
                            .where(m.SalaryRecord.season_id == sid)
                        ).scalar_one()
                    ),
                }
            )
        run = champion(db, "contribution")
        mrun = champion(db, "market")
        last_ing = db.execute(
            select(m.IngestionRun)
            .where(m.IngestionRun.status == "succeeded")
            .order_by(m.IngestionRun.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        latest_game = db.execute(select(func.max(m.Game.game_date))).scalar_one_or_none()
        return ok(
            {
                "product": "ValYou",
                "descriptor": "NBA player valuation",
                "version": __version__,
                "data_mode": settings.data_mode,
                "data_mode_label": "Historical snapshot (not live)"
                if settings.data_mode == "historical"
                else "Synthetic demo data (fictional players)",
                "data_version": current_data_version(db),
                "latest_game_date": latest_game,
                "last_ingestion": None
                if last_ing is None
                else {"id": last_ing.id, "finished_at": last_ing.finished_at},
                "seasons": seasons,
                "default_season": seasons[-1]["id"] if seasons else None,
                "windows": list(WINDOW_KINDS),
                "models": {
                    "contribution": run.version if run else None,
                    "market": mrun.version if mrun else None,
                },
                "admin_enabled": bool(settings.admin_token),
                "freshness": queries.freshness(db),
            }
        )

    # ---------------------------------------------------------------- players
    @app.get(f"{api}/players")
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

    @app.get(f"{api}/players/search")
    def search(
        db: Session = Depends(get_db),
        q: str = Query(min_length=1, max_length=64),
        limit: int = Query(default=10, ge=1, le=25),
    ):
        from valyou.ingest.normalize import name_key

        k = name_key(q)
        rows = db.execute(
            select(
                m.Player.id, m.Player.name, m.Player.first_season, m.Player.last_season, m.Player.is_synthetic
            )
            .where(m.Player.name_key.like(f"%{k}%"))
            .order_by(m.Player.last_season.desc(), m.Player.name)
            .limit(limit)
        ).all()
        return ok(
            [
                {"id": r[0], "name": r[1], "first_season": r[2], "last_season": r[3], "is_synthetic": r[4]}
                for r in rows
            ]
        )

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

    @app.get(f"{api}/offseason")
    def offseason(
        db: Session = Depends(get_db),
        season: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
        team: str | None = Query(default=None, max_length=64),
        kind: str | None = Query(default=None, pattern="^(" + "|".join(queries.OFFSEASON_KINDS) + ")$"),
    ):
        return ok(queries.offseason(db, season, team, kind))

    @app.get(f"{api}/players/{{player_id}}")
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

    @app.get(f"{api}/players/{{player_id}}/valuation")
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

    @app.get(f"{api}/players/{{player_id}}/history")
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

    @app.get(f"{api}/players/{{player_id}}/game-logs")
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
    @app.get(f"{api}/comparisons")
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
            as_of = (
                se.regular_season_end if se else db.execute(select(func.max(m.Game.game_date))).scalar_one()
            )
        out = []
        for pid in pids:
            try:
                v = valuation(db, pid, as_of=as_of, window=window, start=start, end=end, season_id=season)
                v.pop("comparables", None)
                v.pop("missing_signals", None)
                out.append({"player_id": pid, "ok": True, "valuation": v})
            except ValuationUnavailable as exc:
                p = db.get(m.Player, pid)
                out.append(
                    {"player_id": pid, "ok": False, "name": p.name if p else None, "reason": exc.reason}
                )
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

    # ---------------------------------------------------------------- teams
    @app.get(f"{api}/teams")
    def teams(db: Session = Depends(get_db), season: str = Query(pattern=r"^\d{4}-\d{2}$")):
        rows = db.execute(
            select(m.TeamSeason.team_id, m.TeamSeason.tricode, m.TeamSeason.city, m.TeamSeason.name)
            .where(m.TeamSeason.season_id == season)
            .order_by(m.TeamSeason.tricode)
        ).all()
        return ok([{"id": r[0], "tricode": r[1], "name": f"{r[2]} {r[3]}"} for r in rows])

    @app.get(f"{api}/teams/{{team_id}}/context")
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
        names = dict(
            db.execute(select(m.Player.id, m.Player.name).where(m.Player.id.in_(list(rot.index)))).all()
        )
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
    @app.get(f"{api}/overview")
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
            ].rename(
                columns={"value": "prev_value", "contribution": "prev_contribution", "games": "prev_games"}
            )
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
                select(m.ValuationPool).where(
                    m.ValuationPool.season_id == season, m.ValuationPool.as_of == snap
                )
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

    # ---------------------------------------------------------------- simulations & jobs
    @app.post(f"{api}/simulations", status_code=202)
    def create_simulation(req: SimulationRequest, db: Session = Depends(get_db)):
        if req.draws > settings.sim_max_draws:
            raise HTTPException(422, f"draws must be at most {settings.sim_max_draws}")
        if db.get(m.Player, req.player_id) is None:
            raise HTTPException(404, "Player not found.")
        active = db.execute(
            select(func.count())
            .select_from(m.Job)
            .where(m.Job.kind == "simulation", m.Job.status.in_(["queued", "running"]))
        ).scalar_one()
        if active >= 20:
            raise HTTPException(429, "Too many simulations queued; try again shortly.")
        job, token = enqueue(db, "simulation", req.model_dump(mode="json"))
        return ok({"job_id": job.id, "job_token": token, "status": job.status})

    def _job_out(j: m.Job) -> dict:
        return {
            "id": j.id,
            "kind": j.kind,
            "status": j.status,
            "progress": j.progress,
            "message": j.message,
            "error": j.error,
            "cancel_requested": j.cancel_requested,
            "created_at": j.created_at,
            "started_at": j.started_at,
            "finished_at": j.finished_at,
            "params": j.params,
        }

    @app.get(f"{api}/jobs/{{job_id}}")
    def get_job(job_id: int, db: Session = Depends(get_db)):
        j = db.get(m.Job, job_id)
        if j is None:
            raise HTTPException(404, "Job not found.")
        return ok(_job_out(j))

    @app.post(f"{api}/jobs/{{job_id}}/cancel")
    def cancel_job(job_id: int, request: Request, db: Session = Depends(get_db)):
        j = db.get(m.Job, job_id)
        if j is None:
            raise HTTPException(404, "Job not found.")
        tok = request.headers.get("X-Job-Token")
        admin = settings.admin_token and request.headers.get("X-Admin-Token") == settings.admin_token
        if not admin and (not tok or hash_token(tok) != j.owner):
            raise HTTPException(403, "Only the job's creator (job token) or an admin can cancel it.")
        if j.status not in ("queued", "running"):
            raise HTTPException(409, f"Job is already {j.status}.")
        return ok(_job_out(request_cancel(db, j)))

    @app.get(f"{api}/simulations/{{job_id}}")
    def get_simulation(job_id: int, db: Session = Depends(get_db)):
        j = db.get(m.Job, job_id)
        if j is None or j.kind != "simulation":
            raise HTTPException(404, "Simulation not found.")
        return ok({**_job_out(j), "result": j.result})

    # ---------------------------------------------------------------- models & data
    @app.get(f"{api}/models")
    def models(db: Session = Depends(get_db)):
        runs = db.execute(select(m.ModelRun).order_by(m.ModelRun.id.desc())).scalars().all()
        champs = {k: (c.id if (c := champion(db, k)) else None) for k in ("contribution", "market")}
        promos = (
            db.execute(select(m.ModelPromotion).order_by(m.ModelPromotion.id.desc()).limit(20))
            .scalars()
            .all()
        )
        return ok(
            {
                "champions": champs,
                "runs": [
                    {
                        "id": r.id,
                        "kind": r.kind,
                        "algorithm": r.algorithm,
                        "version": r.version,
                        "status": r.status,
                        "created_at": r.created_at,
                        "data_version": r.data_version,
                        "card": r.card,
                        "is_champion": champs.get(r.kind) == r.id,
                    }
                    for r in runs
                ],
                "promotions": [
                    {
                        "id": p.id,
                        "kind": p.kind,
                        "model_run_id": p.model_run_id,
                        "previous_model_run_id": p.previous_model_run_id,
                        "promoted_at": p.promoted_at,
                        "reason": p.reason,
                    }
                    for p in promos
                ],
                "feature_definitions": [
                    {"name": k, "definition": v[0], "unit": v[1], "kind": v[2]}
                    for k, v in FEATURE_DEFINITIONS.items()
                ],
                "unmeasured": [{"concept": c, "reason": r} for c, r in UNAVAILABLE_CONCEPTS],
                "mapping": {
                    "formula": "value_i = B + (Budget - N*B) * max(PAR_i,0) / sum_pool max(PAR_j,0);  PAR_i = (contribution_i - R) * expected_mpg_i * team_games * availability_i * pace/48 / 100",
                    "replacement_level_default": DEFAULT_REPLACEMENT_LEVEL,
                    "budget_basis": "Estimated league payroll from reported salaries scaled by minutes coverage; extrapolated as a cap ratio for seasons without salary data.",
                    "pool": "All players with at least one played regular-season game in the season through the snapshot date.",
                },
            }
        )

    @app.get(f"{api}/data-status")
    def data_status(db: Session = Depends(get_db)):
        snaps = db.execute(select(m.SourceSnapshot).order_by(m.SourceSnapshot.id)).scalars().all()
        runs = db.execute(select(m.IngestionRun).order_by(m.IngestionRun.id.desc()).limit(10)).scalars().all()
        return ok(
            {
                "data_mode": settings.data_mode,
                "data_version": current_data_version(db),
                "sources": [
                    {
                        "key": k,
                        "title": s.title,
                        "homepage": s.homepage,
                        "license_note": s.license_note,
                        "notes": list(s.notes),
                        "files": [f.name for f in s.files],
                    }
                    for k, s in SOURCES.items()
                ],
                "snapshots": [
                    {
                        "id": s.id,
                        "source": s.source_key,
                        "url": s.url,
                        "retrieved_at": s.retrieved_at,
                        "sha256": s.sha256[:16],
                        "bytes": s.bytes,
                        "rows": s.row_count,
                    }
                    for s in snaps
                ],
                "ingestion_runs": [
                    {
                        "id": r.id,
                        "status": r.status,
                        "started_at": r.started_at,
                        "finished_at": r.finished_at,
                        "data_version": r.data_version,
                        "stats": r.stats,
                        "error": r.error,
                    }
                    for r in runs
                ],
                "coverage": queries.coverage(db),
                "validation_issues": queries.issue_counts(db),
                "connected_mode": {
                    "available": False,
                    "reason": "No live provider is reachable or licensed in this deployment; data is a dated historical snapshot.",
                },
            }
        )

    @app.get(f"{api}/data-status/issues")
    def data_issues(
        db: Session = Depends(get_db),
        reason: str = Query(max_length=64),
        limit: int = Query(default=50, ge=1, le=200),
    ):
        last = db.execute(
            select(func.max(m.IngestionRun.id)).where(m.IngestionRun.status == "succeeded")
        ).scalar_one_or_none()
        rows = (
            db.execute(
                select(m.ValidationIssue)
                .where(m.ValidationIssue.run_id == last, m.ValidationIssue.reason == reason)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return ok(
            [
                {
                    "source": r.source_key,
                    "severity": r.severity,
                    "reason": r.reason,
                    "row_ref": r.row_ref,
                    "payload": r.payload,
                }
                for r in rows
            ]
        )

    # ---------------------------------------------------------------- admin
    @app.get(f"{api}/admin/check", dependencies=[Depends(require_admin)])
    def admin_check():
        return {"ok": True}

    @app.post(f"{api}/admin/ingest", dependencies=[Depends(require_admin)], status_code=202)
    def admin_ingest(db: Session = Depends(get_db), refresh: bool = False):
        job, token = enqueue(db, "ingest", {"refresh": refresh})
        return ok({"job_id": job.id, "job_token": token})

    @app.post(f"{api}/admin/train", dependencies=[Depends(require_admin)], status_code=202)
    def admin_train(req: TrainRequest, db: Session = Depends(get_db)):
        bad = set(req.kinds) - {"contribution", "market"}
        if bad:
            raise HTTPException(422, f"unknown model kinds: {sorted(bad)}")
        job, token = enqueue(db, "train", req.model_dump())
        return ok({"job_id": job.id, "job_token": token})

    @app.post(f"{api}/admin/snapshots", dependencies=[Depends(require_admin)], status_code=202)
    def admin_snapshots(db: Session = Depends(get_db)):
        job, token = enqueue(db, "snapshots", {})
        return ok({"job_id": job.id, "job_token": token})

    @app.post(f"{api}/admin/models/{{run_id}}/promote", dependencies=[Depends(require_admin)])
    def admin_promote(run_id: int, db: Session = Depends(get_db)):
        try:
            p = promote_run(db, run_id, reason="manual promotion via admin API")
            db.commit()
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return ok(
            {
                "promoted": p.model_run_id,
                "previous": p.previous_model_run_id,
                "note": "Rebuild snapshots so league tables use the new champion.",
            }
        )

    @app.post(f"{api}/admin/models/{{kind}}/rollback", dependencies=[Depends(require_admin)])
    def admin_rollback(kind: str, db: Session = Depends(get_db)):
        if kind not in ("contribution", "market"):
            raise HTTPException(404, "unknown model kind")
        try:
            p = rollback(db, kind)
            db.commit()
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return ok({"champion": p.model_run_id, "previous": p.previous_model_run_id})

    @app.post(f"{api}/admin/imports/salaries/preview", dependencies=[Depends(require_admin)])
    async def import_preview(file: UploadFile = File(...), db: Session = Depends(get_db)):
        content = await file.read(settings.max_upload_bytes + 1)
        try:
            return ok(csv_import.preview(db, content, file.filename or ""))
        except csv_import.ImportError_ as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post(f"{api}/admin/imports/salaries/{{import_id}}/commit", dependencies=[Depends(require_admin)])
    def import_commit(import_id: str, db: Session = Depends(get_db)):
        try:
            return ok(csv_import.commit(db, import_id))
        except csv_import.ImportError_ as exc:
            raise HTTPException(422, str(exc)) from exc

    return app


app = create_app()
