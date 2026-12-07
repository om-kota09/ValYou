"""Model runs, data sources, coverage and data-quality issues (the Models & Data page)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from valyou.api import queries
from valyou.api.deps import get_db
from valyou.api.responses import ok
from valyou.config import get_settings
from valyou.db import models as m
from valyou.features.build import FEATURE_DEFINITIONS, UNAVAILABLE_CONCEPTS
from valyou.features.store import current_data_version
from valyou.ingest.sources import SOURCES
from valyou.modeling.registry import champion
from valyou.valuation.mapping import DEFAULT_REPLACEMENT_LEVEL

router = APIRouter()


@router.get("/models")
def models(db: Session = Depends(get_db)):
    runs = db.execute(select(m.ModelRun).order_by(m.ModelRun.id.desc())).scalars().all()
    champs = {k: (c.id if (c := champion(db, k)) else None) for k in ("contribution", "market")}
    promos = (
        db.execute(select(m.ModelPromotion).order_by(m.ModelPromotion.id.desc()).limit(20)).scalars().all()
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


@router.get("/data-status")
def data_status(db: Session = Depends(get_db)):
    snaps = db.execute(select(m.SourceSnapshot).order_by(m.SourceSnapshot.id)).scalars().all()
    runs = db.execute(select(m.IngestionRun).order_by(m.IngestionRun.id.desc()).limit(10)).scalars().all()
    return ok(
        {
            "data_mode": get_settings().data_mode,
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


@router.get("/data-status/issues")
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
