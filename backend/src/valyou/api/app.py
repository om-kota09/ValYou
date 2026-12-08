"""ValYou HTTP API (FastAPI).

This module builds the app: middleware, error handlers and the routers under
``valyou.api.routes``, all mounted at ``/api/v1``.
"""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from valyou import __version__
from valyou.api.responses import clean, ok, records  # noqa: F401 - re-exported for callers
from valyou.api.routes import admin, jobs, league, mlb, models_data, nfl, players, status
from valyou.api.warmup import warm_caches
from valyou.config import get_settings
from valyou.valuation.service import ValuationUnavailable

log = logging.getLogger("valyou.api")

API_PREFIX = "/api/v1"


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
        description="NBA, NFL and MLB player valuation. Estimates, not ground truth.",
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
        status_code = (
            404 if exc.code == "not_found" else 422 if exc.code in ("bad_window", "out_of_range") else 409
        )
        return JSONResponse(status_code=status_code, content={"detail": exc.reason, "code": exc.code})

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse(
            status_code=500, content={"detail": "Internal error. See server logs.", "code": "internal"}
        )

    for module in (status, players, league, jobs, models_data, admin, nfl, mlb):
        app.include_router(module.router, prefix=API_PREFIX)
    return app


app = create_app()
