"""Observation windows.

Dates are the league's scheduled game dates as supplied by the source (US local game date).
All windows are inclusive calendar-date ranges ending at the as-of cutoff; no game after the
cutoff is ever read. "last_7_days" at as_of=D covers D-6..D (seven calendar days).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

WINDOW_KINDS = ("latest_game", "last_7_days", "last_30_days", "season_to_date", "season", "custom", "career")


@dataclass(frozen=True)
class Window:
    kind: str
    start: date | None
    end: date  # inclusive; equals the as-of cutoff unless custom end is earlier

    @property
    def label(self) -> str:
        return {
            "latest_game": "Latest completed game",
            "last_7_days": "Last 7 days",
            "last_30_days": "Last 30 days",
            "season_to_date": "Season to date",
            "season": "Full season",
            "custom": "Custom range",
            "career": "Career (in dataset)",
        }[self.kind]


class WindowError(ValueError):
    pass


def resolve_window(
    kind: str,
    as_of: date,
    *,
    season_start: date | None,
    season_end: date | None = None,
    start: date | None = None,
    end: date | None = None,
    latest_game_date: date | None = None,
) -> Window:
    if kind not in WINDOW_KINDS:
        raise WindowError(f"unknown window '{kind}'")
    if kind == "last_7_days":
        return Window(kind, as_of - timedelta(days=6), as_of)
    if kind == "last_30_days":
        return Window(kind, as_of - timedelta(days=29), as_of)
    if kind == "season_to_date":
        return Window(kind, season_start, as_of)
    if kind == "season":
        e = min(as_of, season_end) if season_end else as_of
        return Window(kind, season_start, e)
    if kind == "career":
        return Window(kind, None, as_of)
    if kind == "latest_game":
        if latest_game_date is None:
            return Window(kind, as_of + timedelta(days=1), as_of)  # empty window
        return Window(kind, latest_game_date, latest_game_date)
    # custom
    if start is None or end is None:
        raise WindowError("custom window requires start and end")
    if start > end:
        raise WindowError("start must be on or before end")
    if end > as_of:
        raise WindowError("custom end cannot be after the as-of cutoff")
    if (end - start).days > 366 * 3:
        raise WindowError("custom window limited to three years")
    return Window(kind, start, end)
