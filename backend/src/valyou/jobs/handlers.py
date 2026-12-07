"""Job handlers executed by the worker process."""

from __future__ import annotations

import json
from datetime import date

from valyou.config import get_settings
from valyou.db.session import session_scope


def _jsonable(obj) -> dict:
    return json.loads(json.dumps(obj, default=str))


def simulation(params: dict, *, progress, should_cancel) -> dict:
    from valyou.simulation.engine import ScenarioInput, run_simulation
    from valyou.valuation.service import get_context, resolve_season
    from valyou.valuation.snapshots import latest_pool

    settings = get_settings()
    with session_scope() as s:
        ctx = get_context(s)
        season_id, as_of, warns = resolve_season(
            ctx.bounds, date.fromisoformat(params["as_of"]), params.get("season")
        )
        pool = latest_pool(s, season_id, as_of, ctx.crun.id, ctx.data_version)
        if pool is None:
            raise RuntimeError("no valuation pool for this season/cutoff; build snapshots first")
        inp = ScenarioInput(
            player_id=int(params["player_id"]),
            team_id=params.get("team_id"),
            projected_mpg=float(params["projected_mpg"]),
            availability=params.get("availability"),
            draws=int(params.get("draws", settings.sim_default_draws)),
            seed=int(params.get("seed", 0)),
            displacement=params.get("displacement", "proportional"),
            preference=params.get("preference", "balanced"),
            replacement_level=params.get("replacement_level"),
            max_runtime_s=settings.sim_max_runtime_s,
        )
        inp.validate(settings.sim_max_draws)
        out = run_simulation(
            ctx, pool, inp, as_of=as_of, season_id=season_id, should_cancel=should_cancel, progress=progress
        )
        out["season"] = season_id
        out["as_of"] = as_of
        out["warnings"] = warns
        out["model_version"] = ctx.crun.version
        out["data_version"] = ctx.data_version
        out["inputs"] = params
        return _jsonable(out)


def ingest(params: dict, *, progress, should_cancel) -> dict:
    from valyou.ingest.pipeline import run_ingestion

    with session_scope() as s:
        run = run_ingestion(s, refresh=bool(params.get("refresh")), progress=progress)
        return _jsonable({"ingestion_run_id": run.id, "stats": run.stats})


def train(params: dict, *, progress, should_cancel) -> dict:
    from valyou.modeling.registry import train_all

    with session_scope() as s:
        runs = train_all(
            s,
            kinds=tuple(params.get("kinds", ["contribution", "market"])),
            promote=bool(params.get("promote", False)),
            progress=progress,
        )
        return _jsonable(
            {
                "model_runs": [{"id": r.id, "version": r.version, "algorithm": r.algorithm} for r in runs],
                "promoted": bool(params.get("promote", False)),
            }
        )


def snapshots(params: dict, *, progress, should_cancel) -> dict:
    from valyou.valuation.service import build_season_matrix
    from valyou.valuation.snapshots import build_snapshots

    with session_scope() as s:
        out = build_snapshots(s, seasons=params.get("seasons"), progress=progress)
        build_season_matrix(s)
        return _jsonable(out)


HANDLERS = {"simulation": simulation, "ingest": ingest, "train": train, "snapshots": snapshots}
