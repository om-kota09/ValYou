"""Shared fixtures.

Unit tests use small hand-built frames. Integration tests share one synthetic demo league
(fictional players, see valyou.demo) that is ingested, trained and snapshotted once per test
session in a temporary directory, so no test ever reads the real historical database or the
network.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

ADMIN_TOKEN = "test-admin-token"


def _clear_caches() -> None:
    from valyou.config import get_settings
    from valyou.db.session import get_engine
    from valyou.features import store
    from valyou.modeling import registry
    from valyou.valuation import service

    get_settings.cache_clear()
    get_engine.cache_clear()
    for name in dir(store):
        fn = getattr(store, name)
        if hasattr(fn, "cache_clear"):
            fn.cache_clear()
    for name in dir(service):
        fn = getattr(service, name)
        if hasattr(fn, "cache_clear"):
            fn.cache_clear()
    registry._artifact_cache.clear()


@pytest.fixture(scope="session")
def demo_dir(tmp_path_factory) -> Iterator[Path]:
    """Environment pointing every ValYou path at a temp dir in demo mode."""
    # VALYOU_TEST_DEMO_DIR reuses a seeded league between runs (handy while iterating locally).
    reuse = os.environ.get("VALYOU_TEST_DEMO_DIR")
    d = Path(reuse) if reuse else tmp_path_factory.mktemp("valyou-demo")
    d.mkdir(parents=True, exist_ok=True)
    env = {
        "VALYOU_DATA_MODE": "demo",
        "VALYOU_DATA_DIR": str(d),
        # VALYOU_TEST_DATABASE_URL runs the suite against another database (e.g. an empty PostgreSQL db).
        "VALYOU_DATABASE_URL": os.environ.get("VALYOU_TEST_DATABASE_URL", f"sqlite:///{d / 'valyou.db'}"),
        "VALYOU_ARTIFACT_DIR": str(d / "artifacts"),
        "VALYOU_METADATA_DIR": str(d / "metadata"),
        "VALYOU_ENABLE_TORCH": "false",
        "VALYOU_WARM_CACHES": "false",
        "VALYOU_ADMIN_TOKEN": ADMIN_TOKEN,
        "VALYOU_MAX_TUNING_TRIALS": "4",
    }
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    _clear_caches()
    yield d
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    _clear_caches()


@pytest.fixture(scope="session")
def demo(demo_dir) -> dict:
    """Ingest, train, promote and snapshot the synthetic league once per session."""
    from valyou.cli import init_db
    from valyou.db.session import session_scope
    from valyou.demo import seed_demo

    if os.environ.get("VALYOU_TEST_DEMO_DIR") and (demo_dir / "seeded.ok").exists():
        return {"reused": str(demo_dir)}
    init_db()
    with session_scope() as s:
        out = seed_demo(s)
    (demo_dir / "seeded.ok").write_text("ok")
    return out


@pytest.fixture
def db(demo):
    from valyou.db.session import get_sessionmaker

    s = get_sessionmaker()()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


@pytest.fixture(scope="session")
def client(demo):
    from fastapi.testclient import TestClient

    from valyou.api.app import create_app

    with TestClient(create_app()) as c:
        yield c
