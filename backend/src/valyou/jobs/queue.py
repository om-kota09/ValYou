"""Durable database-backed job queue.

Jobs are rows in `jobs`. A separate worker process (`valyou worker`) claims queued rows with a
conditional UPDATE (safe with several workers on PostgreSQL; SQLite mode is single-worker),
heartbeats while running, honours cooperative cancellation, and records results or failures.
Nothing CPU-heavy runs inside API request handlers.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import socket
import threading
import time
import traceback
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from valyou.config import get_settings
from valyou.db import models as m
from valyou.db.session import get_sessionmaker

log = logging.getLogger(__name__)

JOB_KINDS = {"simulation", "ingest", "train", "snapshots"}
STALE_HEARTBEAT = timedelta(minutes=5)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def enqueue(session: Session, kind: str, params: dict, *, max_attempts: int = 1) -> tuple[m.Job, str]:
    if kind not in JOB_KINDS:
        raise ValueError(f"unknown job kind {kind}")
    token = secrets.token_urlsafe(16)
    job = m.Job(kind=kind, params=params, status="queued", owner=hash_token(token), max_attempts=max_attempts)
    session.add(job)
    session.commit()
    return job, token


def request_cancel(session: Session, job: m.Job) -> m.Job:
    if job.status == "queued":
        job.status = "cancelled"
        job.finished_at = datetime.utcnow()
        job.message = "cancelled before start"
    elif job.status == "running":
        job.cancel_requested = True
    session.commit()
    return job


def _claim(session: Session, worker_id: str) -> m.Job | None:
    cand = session.execute(
        select(m.Job.id).where(m.Job.status == "queued").order_by(m.Job.id).limit(1)
    ).scalar_one_or_none()
    if cand is None:
        return None
    now = datetime.utcnow()
    res = session.execute(
        update(m.Job)
        .where(m.Job.id == cand, m.Job.status == "queued")
        .values(
            status="running",
            worker_id=worker_id,
            started_at=now,
            heartbeat_at=now,
            attempts=m.Job.attempts + 1,
        )
    )
    session.commit()
    if res.rowcount != 1:
        return None
    return session.get(m.Job, cand)


def recover_stale(session: Session) -> int:
    """Jobs whose worker died mid-run: requeue if attempts remain, else mark failed."""
    cutoff = datetime.utcnow() - STALE_HEARTBEAT
    stale = (
        session.execute(select(m.Job).where(m.Job.status == "running", m.Job.heartbeat_at < cutoff))
        .scalars()
        .all()
    )
    for j in stale:
        if j.attempts < j.max_attempts:
            j.status = "queued"
            j.message = "requeued after worker heartbeat was lost"
        else:
            j.status = "failed"
            j.error = "worker stopped responding (heartbeat lost); resubmit the job"
            j.finished_at = datetime.utcnow()
    session.commit()
    return len(stale)


class JobRunner:
    def __init__(self, handlers: dict, *, worker_id: str | None = None):
        self.handlers = handlers
        self.worker_id = worker_id or f"{socket.gethostname()}-{os.getpid()}"
        self.Session = get_sessionmaker()
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run_forever(self) -> None:
        settings = get_settings()
        with self.Session() as s:
            n = recover_stale(s)
            if n:
                log.info("recovered %d stale jobs", n)
        while not self._stop.is_set():
            if not self.run_once():
                time.sleep(settings.job_poll_interval_s)

    def run_once(self) -> bool:
        with self.Session() as s:
            job = _claim(s, self.worker_id)
            if job is None:
                return False
            job_id = job.id
            kind, params = job.kind, dict(job.params)
        self._execute(job_id, kind, params)
        return True

    def _execute(self, job_id: int, kind: str, params: dict) -> None:
        handler = self.handlers.get(kind)
        last_beat = [0.0]

        def progress(p: float, msg: str = "") -> None:
            now = time.time()
            if now - last_beat[0] < 0.5 and p < 1.0:
                return
            last_beat[0] = now
            with self.Session() as s:
                s.execute(
                    update(m.Job)
                    .where(m.Job.id == job_id)
                    .values(progress=float(p), message=msg[:500], heartbeat_at=datetime.utcnow())
                )
                s.commit()

        def should_cancel() -> bool:
            with self.Session() as s:
                return bool(s.execute(select(m.Job.cancel_requested).where(m.Job.id == job_id)).scalar_one())

        try:
            if handler is None:
                raise RuntimeError(f"no handler for job kind {kind}")
            result = handler(params, progress=progress, should_cancel=should_cancel)
            status, error = "succeeded", None
        except Exception as exc:  # recorded on the job row
            from valyou.simulation.engine import SimulationCancelled

            if isinstance(exc, SimulationCancelled):
                status, error, result = "cancelled", None, None
            else:
                status, error, result = "failed", f"{type(exc).__name__}: {exc}", None
                log.error("job %s failed: %s", job_id, traceback.format_exc())
        with self.Session() as s:
            job = s.get(m.Job, job_id)
            job.status = status
            job.error = _redact(error)
            job.result = result
            job.finished_at = datetime.utcnow()
            job.progress = 1.0 if status == "succeeded" else job.progress
            if status == "cancelled":
                job.message = "cancelled"
            s.commit()


def _redact(msg: str | None) -> str | None:
    if not msg:
        return msg
    settings = get_settings()
    for secret in (settings.admin_token,):
        if secret:
            msg = msg.replace(secret, "***")
    # Credentials embedded in connection URLs or key=value pairs never reach job rows.
    msg = re.sub(r"(\w+://[^:/\s]+:)[^@\s]+@", r"\1***@", msg)
    msg = re.sub(r"(?i)\b(password|passwd|pwd|secret|token|api_key)=\S+", r"\1=***", msg)
    return msg[:2000]
