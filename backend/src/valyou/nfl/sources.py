"""nflverse release files used by the NFL build. Fetched through the shared allow-listed fetcher."""

from __future__ import annotations

from valyou.ingest.sources import SourceFile, SourceSpec
from valyou.nfl.reference import FIRST_SEASON

_REL = "https://github.com/nflverse/nflverse-data/releases/download/"


def _f(tag: str, name: str) -> SourceFile:
    return SourceFile(name, f"{_REL}{tag}/{name}")


def nfl_sources(last_season: int) -> dict[str, SourceSpec]:
    seasons = range(FIRST_SEASON, last_season + 1)
    return {
        "nflverse_players": SourceSpec(
            "nflverse_players",
            "nflverse player directory (ids, positions, birth dates, draft)",
            "https://github.com/nflverse/nflverse-data/releases/tag/players",
            "CC-BY 4.0 (nflverse)",
            (_f("players", "players.parquet"),),
        ),
        "nflverse_player_stats": SourceSpec(
            "nflverse_player_stats",
            "nflverse player stats by season and week (nflfastR, with EPA)",
            "https://github.com/nflverse/nflverse-data/releases/tag/stats_player",
            "CC-BY 4.0 (nflverse)",
            tuple(_f("stats_player", f"stats_player_reg_{y}.parquet") for y in seasons)
            + tuple(_f("stats_player", f"stats_player_week_{y}.parquet") for y in seasons),
        ),
        "nflverse_snap_counts": SourceSpec(
            "nflverse_snap_counts",
            "Snap counts by game (Pro Football Reference via nflverse)",
            "https://github.com/nflverse/nflverse-data/releases/tag/snap_counts",
            "CC-BY 4.0 (nflverse)",
            tuple(_f("snap_counts", f"snap_counts_{y}.parquet") for y in seasons),
        ),
        "otc_contracts": SourceSpec(
            "otc_contracts",
            "OverTheCap contracts and cap numbers by season (via nflverse)",
            "https://overthecap.com/contract-history",
            "OverTheCap data distributed by nflverse; no licence stated, so it is downloaded at build time and not redistributed",
            (_f("contracts", "historical_contracts.parquet"),),
        ),
    }
