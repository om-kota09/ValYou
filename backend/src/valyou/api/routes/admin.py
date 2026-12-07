"""Admin actions behind the X-Admin-Token header: ingest, train, promote, roll back, import salaries."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from valyou.api.deps import get_db, require_admin
from valyou.api.responses import ok
from valyou.config import get_settings
from valyou.ingest import csv_import
from valyou.jobs.queue import enqueue
from valyou.modeling.registry import promote_run, rollback

router = APIRouter(dependencies=[Depends(require_admin)])


class TrainRequest(BaseModel):
    kinds: list[str] = Field(default_factory=lambda: ["contribution", "market"])
    promote: bool = False


@router.get("/admin/check")
def admin_check():
    return {"ok": True}


@router.post("/admin/ingest", status_code=202)
def admin_ingest(db: Session = Depends(get_db), refresh: bool = False):
    job, token = enqueue(db, "ingest", {"refresh": refresh})
    return ok({"job_id": job.id, "job_token": token})


@router.post("/admin/train", status_code=202)
def admin_train(req: TrainRequest, db: Session = Depends(get_db)):
    bad = set(req.kinds) - {"contribution", "market"}
    if bad:
        raise HTTPException(422, f"unknown model kinds: {sorted(bad)}")
    job, token = enqueue(db, "train", req.model_dump())
    return ok({"job_id": job.id, "job_token": token})


@router.post("/admin/snapshots", status_code=202)
def admin_snapshots(db: Session = Depends(get_db)):
    job, token = enqueue(db, "snapshots", {})
    return ok({"job_id": job.id, "job_token": token})


@router.post("/admin/models/{run_id}/promote")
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


@router.post("/admin/models/{kind}/rollback")
def admin_rollback(kind: str, db: Session = Depends(get_db)):
    if kind not in ("contribution", "market"):
        raise HTTPException(404, "unknown model kind")
    try:
        p = rollback(db, kind)
        db.commit()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return ok({"champion": p.model_run_id, "previous": p.previous_model_run_id})


@router.post("/admin/imports/salaries/preview")
async def import_preview(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content = await file.read(get_settings().max_upload_bytes + 1)
    try:
        return ok(csv_import.preview(db, content, file.filename or ""))
    except csv_import.ImportError_ as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/admin/imports/salaries/{import_id}/commit")
def import_commit(import_id: str, db: Session = Depends(get_db)):
    try:
        return ok(csv_import.commit(db, import_id))
    except csv_import.ImportError_ as exc:
        raise HTTPException(422, str(exc)) from exc
