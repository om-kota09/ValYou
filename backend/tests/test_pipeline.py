"""Validation isolation, simulation constraints, recovery and reproducibility."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pytest


# ------------------------------------------------------------------ validation isolation
def test_split_seasons_are_disjoint_and_chronological():
    from valyou.modeling.registry import CONTRIBUTION_SPLITS, MARKET_SPLITS

    for sp in (CONTRIBUTION_SPLITS, MARKET_SPLITS):
        held = [sp.val, sp.calib, sp.test]
        assert len(set(held)) == 3 and not set(held) & set(sp.train)
        assert max(sp.train) < sp.val < sp.calib < sp.test


def test_tuning_and_fitting_never_see_held_out_seasons(demo, db, monkeypatch):
    """Record every training call during a suite run and check which target seasons it saw."""
    from valyou.features.build import MODEL_FEATURES
    from valyou.features.store import current_data_version, load_impact, load_logs
    from valyou.modeling import train as T
    from valyou.modeling.algorithms import algorithm_specs
    from valyou.modeling.datasets import build_contribution_dataset
    from valyou.modeling.registry import CONTRIBUTION_SPLITS, get_or_fit_shrinkage

    dv = current_data_version(db)
    logs = load_logs(db, dv)
    df = build_contribution_dataset(logs, load_impact(db), get_or_fit_shrinkage(logs, dv))
    y_to_season = {}
    seen: list[set[str]] = []
    real_fit = T.fit_pipeline

    def spy(est, X, y, w):
        key = (len(y), round(float(np.sum(y)), 6))
        seen.append(y_to_season.get(key, {"?"}))
        return real_fit(est, X, y, w)

    d = df[df.has_target]
    # Index every possible training subset the suite could build by its (size, target sum) signature.
    seasons = sorted(d.target_season.unique())
    for i in range(len(seasons)):
        for j in range(i, len(seasons)):
            sub = d[d.target_season.isin(seasons[i : j + 1])]
            y_to_season[(len(sub), round(float(sub.target.sum()), 6))] = set(seasons[i : j + 1])
    monkeypatch.setattr(T, "fit_pipeline", spy)
    monkeypatch.setattr(T, "_algos", lambda f: [s for s in algorithm_specs(f, 2) if s.name == "ridge"])
    T.run_suite(
        "contribution",
        df,
        MODEL_FEATURES,
        CONTRIBUTION_SPLITS,
        target_def="t",
        units="u",
        data_version=dv,
        shrinkage={},
        limitations=[],
        backtest_origins=[],
    )
    sp = CONTRIBUTION_SPLITS
    assert seen and all("?" not in s for s in seen)
    allowed_final = set(sp.train) | {sp.val}
    for s in seen:
        assert sp.calib not in s and sp.test not in s  # calibration and test seasons are never fit on
        assert s <= allowed_final


def test_conformal_quantile_has_finite_sample_coverage():
    from valyou.modeling.train import conformal_quantiles

    rng = np.random.default_rng(3)
    resid = rng.normal(0, 1, 500)
    q = conformal_quantiles(resid, pd.Series(["all"] * 500))
    fresh = np.abs(rng.normal(0, 1, 20000))
    assert (fresh <= q["all"]["q"]).mean() == pytest.approx(0.8, abs=0.03)


# ------------------------------------------------------------------ simulation constraints
def test_displacement_rules_conserve_minutes():
    from valyou.simulation.engine import displace

    rot = pd.DataFrame({"mpg": [34.0, 30.0, 20.0, 10.0]}, index=[1, 2, 3, 4])
    ratings = pd.Series({1: 5.0, 2: 1.0, 3: -1.0, 4: -3.0})
    p = displace(rot, 12.0, "proportional", ratings)
    assert p.sum() == pytest.approx(12.0) and (p <= rot.mpg).all()
    lo = displace(rot, 12.0, "lowest_rated_first", ratings)
    assert lo[4] == 10.0 and lo[3] == pytest.approx(2.0) and lo[[1, 2]].sum() == 0
    assert displace(rot, 500.0, "proportional", ratings).sum() == pytest.approx(rot.mpg.sum())


def test_scenario_validation():
    from valyou.simulation.engine import ScenarioInput, SimulationError

    ok = dict(player_id=1, team_id=None, projected_mpg=30, availability=None, draws=1000, seed=1)
    ScenarioInput(**ok).validate(20000)
    for bad in (
        {"projected_mpg": 49},
        {"availability": 1.5},
        {"draws": 50},
        {"draws": 50000},
        {"displacement": "x"},
        {"preference": "x"},
    ):
        with pytest.raises(SimulationError):
            ScenarioInput(**{**ok, **bad}).validate(20000)


def test_simulation_cancellation(demo, db):
    from valyou.simulation.engine import ScenarioInput, SimulationCancelled, run_simulation
    from valyou.valuation.service import get_context
    from valyou.valuation.snapshots import latest_pool

    ctx = get_context(db)
    pool = latest_pool(db, "2018-19", datetime(2019, 6, 30).date(), ctx.crun.id, ctx.data_version)
    pid = int(
        pd.read_sql(
            "SELECT player_id FROM valuation_snapshots WHERE season_id='2018-19' ORDER BY value DESC LIMIT 1",
            db.connection(),
        ).iloc[0, 0]
    )
    inp = ScenarioInput(player_id=pid, team_id=None, projected_mpg=30, availability=None, draws=5000, seed=1)
    with pytest.raises(SimulationCancelled):
        run_simulation(ctx, pool, inp, as_of=pool.as_of, season_id="2018-19", should_cancel=lambda: True)


# ------------------------------------------------------------------ recovery
def test_stale_running_jobs_are_requeued_or_failed(demo, db):
    from valyou.db import models as m
    from valyou.jobs.queue import enqueue, recover_stale

    j1, _ = enqueue(db, "simulation", {"x": 1}, max_attempts=2)
    j2, _ = enqueue(db, "simulation", {"x": 2}, max_attempts=1)
    old = datetime.utcnow() - timedelta(hours=1)
    for j in (j1, j2):
        j.status, j.attempts, j.heartbeat_at = "running", 1, old
    db.commit()
    assert recover_stale(db) == 2
    db.refresh(j1)
    db.refresh(j2)
    assert j1.status == "queued" and j2.status == "failed" and "heartbeat" in j2.error
    for j in (j1, j2):  # leave the shared queue clean for other tests
        j.status = "cancelled"
    db.commit()
    assert db.get(m.Job, j1.id).status == "cancelled"


def test_failed_job_records_a_redacted_error(demo, db):
    from conftest import ADMIN_TOKEN

    from valyou.jobs.queue import JobRunner, enqueue

    def boom(params, progress, should_cancel):
        raise RuntimeError(f"db postgresql://valyou:s3cret@db/valyou password=hunter2 token {ADMIN_TOKEN}")

    job, _ = enqueue(db, "simulation", {"player_id": -1})
    JobRunner({"simulation": boom}, worker_id="t").run_once()
    db.refresh(job)
    assert job.status == "failed"
    for secret in ("hunter2", "s3cret", ADMIN_TOKEN):
        assert secret not in job.error


def test_fetch_falls_back_to_cache_and_blocks_unlisted_hosts(tmp_path, monkeypatch):
    from valyou.config import get_settings
    from valyou.ingest import sources

    monkeypatch.setenv("VALYOU_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VALYOU_DATA_MODE", "historical")
    monkeypatch.setenv("VALYOU_HTTP_MAX_RETRIES", "2")
    get_settings.cache_clear()
    try:
        spec = sources.SOURCES["erikgregorywebb_salaries"]
        cached = tmp_path / "raw" / spec.key / spec.files[0].name
        cached.parent.mkdir(parents=True)
        cached.write_text("rank,name,position,team,salary,season\n")
        failing = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503)))
        out = sources.fetch_source(spec.key, refresh=True, client=failing, sleep=lambda s: None)
        assert out[0].from_cache and out[0].path == cached
        cached.unlink()
        with pytest.raises(sources.FetchError):
            sources.fetch_source(spec.key, refresh=True, client=failing, sleep=lambda s: None)
        with pytest.raises(sources.FetchError):
            sources._check_allowed("https://evil.example.com/x.csv")
        with pytest.raises(sources.FetchError):
            sources._check_allowed("http://raw.githubusercontent.com/x.csv")
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_tampered_artifact_is_refused(demo, db, tmp_path):
    from valyou.modeling.registry import champion
    from valyou.modeling.train import ArtifactIntegrityError, load_artifact

    run = champion(db, "contribution")
    data = Path(run.artifact_path).read_bytes()
    evil = tmp_path / "model.joblib"
    evil.write_bytes(data + b"\x00")
    with pytest.raises(ArtifactIntegrityError):
        load_artifact(str(evil), run.artifact_sha256)
    assert load_artifact(run.artifact_path, run.artifact_sha256)["features"]


def test_promotion_and_rollback_are_append_only(demo, db):
    from sqlalchemy import func, select

    from valyou.db import models as m
    from valyou.modeling.registry import champion, promote_run, rollback, train_all

    before = champion(db, "market").id
    if (
        db.execute(
            select(func.count()).select_from(m.ModelRun).where(m.ModelRun.kind == "market")
        ).scalar_one()
        < 2
    ):
        train_all(db, kinds=("market",), promote=False)
        db.commit()
    assert champion(db, "market").id == before  # training without promotion never changes the champion
    n = db.execute(select(func.count()).select_from(m.ModelPromotion)).scalar_one()
    other = (
        db.execute(select(m.ModelRun.id).where(m.ModelRun.kind == "market", m.ModelRun.id != before))
        .scalars()
        .first()
    )
    promote_run(db, other, reason="test")
    db.commit()
    assert champion(db, "market").id == other
    rollback(db, "market")
    db.commit()
    assert champion(db, "market").id == before
    assert db.execute(select(func.count()).select_from(m.ModelPromotion)).scalar_one() == n + 2


# ------------------------------------------------------------------ reproducibility
def test_demo_generator_is_deterministic():
    from valyou.demo import generate

    a, b = generate(5), generate(5)
    for k in a:
        pd.testing.assert_frame_equal(a[k], b[k])
    assert not generate(6)["salaries"].equals(a["salaries"])


def test_training_records_versions_and_split_metadata(demo, db):
    import json
    from pathlib import Path

    from valyou.modeling.registry import champion

    run = champion(db, "contribution")
    assert run.data_version in run.version and "fv1" in run.version
    card = json.loads(Path(run.card_path).read_text()) if getattr(run, "card_path", None) else run.metrics
    assert card


def test_coverage_by_cutoff_replays_only_held_out_seasons(demo, db):
    from valyou.modeling.cutoff_coverage import coverage_by_cutoff, to_markdown
    from valyou.modeling.registry import CONTRIBUTION_SPLITS, MARKET_SPLITS

    rows = coverage_by_cutoff(db)
    assert rows, "expected at least one cutoff row on the demo league"
    held_out = {
        "contribution": {CONTRIBUTION_SPLITS.calib, CONTRIBUTION_SPLITS.test},
        "market": {MARKET_SPLITS.calib, MARKET_SPLITS.test},
    }
    for r in rows:
        assert r["target_season"] in held_out[r["kind"]]
        assert 0.0 <= r["coverage"] <= 1.0 and r["n"] >= 20 and r["mean_width"] > 0
    for kind in {r["kind"] for r in rows}:
        for split in ("calibration", "test"):
            dates = [r["as_of"] for r in rows if r["kind"] == kind and r["split"] == split]
            assert dates == sorted(dates)
    assert "80% coverage" in to_markdown(rows)
