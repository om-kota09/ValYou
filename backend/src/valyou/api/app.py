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

# One line per section of the API docs at /api/v1/docs.
_TAGS = {
    "status": "Health checks and the site meta: data mode, seasons and freshness.",
    "nba players": "NBA player search, profiles, valuations, history and comparisons.",
    "nba league": "NBA league overview, teams and off-season moves.",
    "nba models": "NBA model runs, metrics and data coverage.",
    "jobs": "Scenario Lab simulations and the status of background jobs.",
    "nfl": "NFL meta, player lists and profiles.",
    "mlb": "MLB meta, player lists and profiles.",
}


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
        # Under the /api/v1 prefix, so the same proxy that serves the API serves its docs too.
        docs_url=f"{API_PREFIX}/docs",
        openapi_url=f"{API_PREFIX}/openapi.json",
        redoc_url=None,
        openapi_tags=[{"name": name, "description": text} for name, text in _TAGS.items()],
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

    for module, tag in (
        (status, "status"),
        (players, "nba players"),
        (league, "nba league"),
        (jobs, "jobs"),
        (models_data, "nba models"),
        (nfl, "nfl"),
        (mlb, "mlb"),
    ):
        # nfl and mlb already tag themselves; adding the tag again would list their routes twice.
        tags = None if module.router.tags else [tag]
        app.include_router(module.router, prefix=API_PREFIX, tags=tags)
    # The token-protected admin routes work as before but stay out of the public schema.
    app.include_router(admin.router, prefix=API_PREFIX, include_in_schema=False)
    return app


app = create_app()
