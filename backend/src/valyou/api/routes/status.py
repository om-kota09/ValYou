"""Health checks and the app metadata the web client loads first."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from valyou import __version__
from valyou.api import queries
from valyou.api.deps import get_db
from valyou.api.responses import ok
from valyou.api.warmup import _warmed
from valyou.config import get_settings
from valyou.db import models as m
from valyou.features.store import current_data_version
from valyou.features.windows import WINDOW_KINDS
from valyou.modeling.registry import champion

router = APIRouter()


@router.get("/health/warm")
def warm():
    """200 once the warm-up has finished (or was skipped), so a host can hold traffic until then."""
    if _warmed.is_set() or not get_settings().warm_caches:
        return {"warm": True}
    raise HTTPException(503, "warming caches")


@router.get("/health/live")
def live():
    return {"status": "ok"}


@router.get("/health/ready")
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
@router.get("/meta")
def meta(db: Session = Depends(get_db)):
    settings = get_settings()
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
            "descriptor": "Player valuation for the NBA, NFL and MLB",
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
