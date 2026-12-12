"""Player-name search ranking shared by the three leagues.

Names are compared after folding accents, case and punctuation (`name_key`), so "jose ramirez"
finds "José Ramírez", "oneal" finds "O'Neal", and "%" or "_" are plain characters, not SQL
wildcards. Matches are ranked: the whole name, then names starting with the query, then names
with a word starting with it, then any other match; ties go to whoever played most recently.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from valyou.ingest.normalize import name_key


def match_rank(query: str, key: str) -> int | None:
    """0 for the whole name, 1 for a prefix, 2 for a word prefix, 3 for a substring, else None."""
    if not query or query not in key:
        return None
    if key == query:
        return 0
    if key.startswith(query):
        return 1
    if f" {query}" in f" {key}":
        return 2
    return 3


def rank_hits(q: str, candidates: Iterable[tuple[str, Any, str, Any]], limit: int) -> list[Any]:
    """Best `limit` payloads for `q`. Each candidate is (name key, recency, name, payload).

    Recency is any value that sorts later for more recent players (a season number or "2026-27");
    missing recency sorts last.
    """
    k = name_key(q)
    scored = []
    for key, recency, name, payload in candidates:
        r = match_rank(k, key)
        if r is not None:
            scored.append((r, recency is None, recency, name, payload))
    # Rank ascending, then most recent first, then name.
    scored.sort(key=lambda t: (t[0], t[1], _desc(t[2]), t[3]))
    return [t[4] for t in scored[:limit]]


class _Desc:
    __slots__ = ("v",)

    def __init__(self, v: Any) -> None:
        self.v = v

    def __lt__(self, other: _Desc) -> bool:
        return self.v > other.v

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Desc) and self.v == other.v


def _desc(v: Any) -> _Desc:
    return _Desc(v if v is not None else 0)
