"""ValYou command line: `uv run valyou --help`."""

from __future__ import annotations

import json
import logging
import signal
from pathlib import Path

import typer

app = typer.Typer(help="ValYou: player valuation backend commands (NBA, NFL, MLB).", no_args_is_help=True)
BACKEND_DIR = Path(__file__).resolve().parents[2]


def _log():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def _progress(p: float, msg: str) -> None:
    typer.echo(f"[{p:5.0%}] {msg}")


@app.command("init-db")
def init_db() -> None:
    """Apply database migrations (alembic upgrade head)."""
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")
    typer.echo("database is at the latest migration")


@app.command()
def ingest(refresh: bool = typer.Option(False, help="Re-download sources even if cached.")) -> None:
    """Fetch allowlisted historical sources and load them idempotently."""
    _log()
    from valyou.db.session import session_scope
    from valyou.ingest.pipeline import run_ingestion

    with session_scope() as s:
        run = run_ingestion(s, refresh=refresh, progress=_progress)
        typer.echo(json.dumps(run.stats, indent=2, default=str))


@app.command()
def train(
    promote: bool = typer.Option(True, help="Promote the selected models."),
    kinds: str = "contribution,market",
) -> None:
    """Train, compare and (optionally) promote models on chronological splits."""
    _log()
    from valyou.db.session import session_scope
    from valyou.modeling.registry import train_all

    with session_scope() as s:
        for r in train_all(s, kinds=tuple(kinds.split(",")), promote=promote, progress=_progress):
            typer.echo(f"{r.kind}: {r.version} ({r.card['selection_rationale']})")


@app.command()
def snapshots() -> None:
    """Build point-in-time valuation snapshots and the comparables matrix."""
    _log()
    from valyou.db.session import session_scope
    from valyou.valuation.service import build_season_matrix
    from valyou.valuation.snapshots import build_snapshots

    with session_scope() as s:
        typer.echo(json.dumps(build_snapshots(s, progress=_progress), default=str))
        build_season_matrix(s)


@app.command("coverage-by-cutoff")
def coverage_by_cutoff() -> None:
    """Measure champion interval coverage at each in-season snapshot of the held-out seasons."""
    _log()
    from valyou.config import get_settings
    from valyou.db.session import session_scope
    from valyou.modeling.cutoff_coverage import coverage_by_cutoff as run
    from valyou.modeling.cutoff_coverage import to_markdown

    with session_scope() as s:
        rows = run(s)
    out = get_settings().metadata_dir / "coverage-by-cutoff.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2))
    typer.echo(to_markdown(rows))
    typer.echo(f"wrote {out}")


@app.command("nfl-build")
def nfl_build(refresh: bool = typer.Option(False, help="Re-download nflverse files even if cached.")) -> None:
    """Fetch nflverse and OverTheCap data, fit the NFL models and store NFL valuations."""
    _log()
    init_db()
    from valyou.db.session import session_scope
    from valyou.nfl.build import build

    with session_scope() as s:
        typer.echo(json.dumps(build(s, refresh=refresh, progress=_progress), default=str))


@app.command("mlb-build")
def mlb_build(
    refresh: bool = typer.Option(False, help="Re-download Retrosheet and salary files even if cached."),
) -> None:
    """Fetch Retrosheet, Chadwick and salary data, fit the MLB models and store MLB valuations."""
    _log()
    init_db()
    from valyou.db.session import session_scope
    from valyou.mlb.build import build

    with session_scope() as s:
        typer.echo(json.dumps(build(s, refresh=refresh, progress=_progress), default=str))


@app.command()
def bootstrap() -> None:
    """init-db + ingest + train + snapshots (first-time setup)."""
    init_db()
    ingest(refresh=False)
    train(promote=True, kinds="contribution,market")
    snapshots()


@app.command()
def promote(run_id: int, reason: str = "manual promotion (CLI)") -> None:
    from valyou.db.session import session_scope
    from valyou.modeling.registry import promote_run

    with session_scope() as s:
        p = promote_run(s, run_id, reason=reason)
        typer.echo(
            f"promoted run {p.model_run_id} (previous {p.previous_model_run_id}); rebuild snapshots next"
        )


@app.command()
def rollback(kind: str) -> None:
    from valyou.db.session import session_scope
    from valyou.modeling import registry

    with session_scope() as s:
        p = registry.rollback(s, kind)
        typer.echo(f"{kind} champion is now run {p.model_run_id}; rebuild snapshots next")


@app.command()
def worker() -> None:
    """Run the durable job worker (simulations, ingestion, training, snapshots)."""
    _log()
    from valyou.jobs.handlers import HANDLERS
    from valyou.jobs.queue import JobRunner

    runner = JobRunner(HANDLERS)
    signal.signal(signal.SIGTERM, lambda *_: runner.stop())
    signal.signal(signal.SIGINT, lambda *_: runner.stop())
    typer.echo(f"worker {runner.worker_id} polling for jobs")
    runner.run_forever()


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    """Run the API server."""
    import uvicorn

    uvicorn.run("valyou.api.app:app", host=host, port=port, reload=reload)


@app.command("demo-seed")
def demo_seed() -> None:
    """Load deterministic synthetic fixtures with fictional players (demo mode)."""
    _log()
    from valyou.db.session import session_scope
    from valyou.demo import seed_demo

    with session_scope() as s:
        typer.echo(json.dumps(seed_demo(s), default=str))


if __name__ == "__main__":
    app()
