"""Scenario Lab simulations and the background jobs that run them."""

from __future__ import annotations

import hmac
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from valyou.api.deps import get_db
from valyou.api.responses import ok
from valyou.config import get_settings
from valyou.db import models as m
from valyou.jobs.queue import enqueue, hash_token, request_cancel

router = APIRouter()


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


@router.post("/simulations", status_code=202)
def create_simulation(req: SimulationRequest, db: Session = Depends(get_db)):
    settings = get_settings()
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


@router.get("/jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db)):
    j = db.get(m.Job, job_id)
    if j is None:
        raise HTTPException(404, "Job not found.")
    return ok(_job_out(j))


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: int, request: Request, db: Session = Depends(get_db)):
    j = db.get(m.Job, job_id)
    if j is None:
        raise HTTPException(404, "Job not found.")
    tok = request.headers.get("X-Job-Token")
    admin_token = get_settings().admin_token
    given = request.headers.get("X-Admin-Token") or ""
    admin = bool(admin_token) and hmac.compare_digest(given.encode(), admin_token.encode())
    if not admin and (not tok or hash_token(tok) != j.owner):
        raise HTTPException(403, "Only the job's creator (job token) or an admin can cancel it.")
    if j.status not in ("queued", "running"):
        raise HTTPException(409, f"Job is already {j.status}.")
    return ok(_job_out(request_cancel(db, j)))


@router.get("/simulations/{job_id}")
def get_simulation(job_id: int, db: Session = Depends(get_db)):
    j = db.get(m.Job, job_id)
    if j is None or j.kind != "simulation":
        raise HTTPException(404, "Simulation not found.")
    return ok({**_job_out(j), "result": j.result})
