"""Season-specific salary cap figures.

These are the league-announced salary cap amounts. They were compiled from published NBA
salary-cap announcements and could not be re-fetched from nba.com inside the build
environment (egress to NBA domains is blocked there). Each figure is kept per season so that
no historical season silently uses today's rules. See DATA_SOURCES.md.
"""

from __future__ import annotations

SALARY_CAP_BY_SEASON: dict[str, int] = {
    "2009-10": 57_700_000,
    "2010-11": 58_044_000,
    "2011-12": 58_044_000,
    "2012-13": 58_044_000,
    "2013-14": 58_679_000,
    "2014-15": 63_065_000,
    "2015-16": 70_000_000,
    "2016-17": 94_143_000,
    "2017-18": 99_093_000,
    "2018-19": 101_869_000,
    "2019-20": 109_140_000,
    "2020-21": 109_140_000,
    "2021-22": 112_414_000,
    "2022-23": 123_655_000,
    "2023-24": 136_021_000,
    "2024-25": 140_588_000,
    "2025-26": 154_647_000,
    "2026-27": 164_961_000,  # NBA Communications, June 30, 2026
}

CAP_SOURCE_NOTE = (
    "League-announced salary cap, compiled from NBA salary-cap announcements; "
    "not re-verified against nba.com in the build environment (blocked)."
)


def season_id_from_end_year(end_year: int) -> str:
    return f"{end_year - 1}-{str(end_year)[-2:]}"


def end_year_from_season_id(season_id: str) -> int:
    start = int(season_id[:4])
    return start + 1


def cap_for(season_id: str) -> int | None:
    return SALARY_CAP_BY_SEASON.get(season_id)
