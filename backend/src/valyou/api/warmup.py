"""Background cache warm-up run when the API starts."""

from __future__ import annotations

import logging
import threading

log = logging.getLogger("valyou.api")

_warmed = threading.Event()


def warm_caches() -> None:
    """Populate the process caches used by valuation requests. Failures are logged, never raised."""
    from valyou.db.session import session_scope
    from valyou.valuation.service import _season_matrix, get_context

    try:
        with session_scope() as s:
            ctx = get_context(s)
            _season_matrix(ctx.data_version)
        log.info("caches warmed")
    except Exception as exc:  # noqa: BLE001 - warm-up is best effort (e.g. before first ingest)
        log.info("cache warm-up skipped: %s", exc)
    finally:
        _warmed.set()
