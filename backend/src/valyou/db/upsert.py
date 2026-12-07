"""Dialect-aware idempotent upserts (SQLite and PostgreSQL)."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from sqlalchemy import Table
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session


def _clean(v):
    if isinstance(v, float) and math.isnan(v):
        return None
    if v is not None and type(v).__module__ == "numpy":
        return v.item()
    try:
        import pandas as pd

        if v is pd.NaT or (not isinstance(v, (str, bytes, dict, list)) and pd.isna(v)):
            return None
    except (TypeError, ValueError):
        pass
    return v


def upsert(
    session: Session,
    table: Table,
    rows: Iterable[dict],
    conflict_cols: Sequence[str],
    update_cols: Sequence[str] | None = None,
    chunk: int | None = None,
) -> int:
    # Stay under SQLite's bound-parameter limit (32766) for wide tables.
    chunk = chunk or max(1, 30000 // max(1, len(table.columns)))
    dialect = session.get_bind().dialect.name
    ins = postgresql.insert if dialect == "postgresql" else sqlite.insert
    buf: list[dict] = []
    n = 0

    def flush():
        nonlocal n
        if not buf:
            return
        stmt = ins(table).values(buf)
        cols = (
            update_cols
            if update_cols is not None
            else [c.name for c in table.columns if c.name not in conflict_cols and c.name != "id"]
        )
        if cols:
            stmt = stmt.on_conflict_do_update(
                index_elements=list(conflict_cols), set_={c: stmt.excluded[c] for c in cols}
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=list(conflict_cols))
        session.execute(stmt)
        n += len(buf)
        buf.clear()

    for r in rows:
        buf.append({k: _clean(v) for k, v in r.items()})
        if len(buf) >= chunk:
            flush()
    flush()
    return n
