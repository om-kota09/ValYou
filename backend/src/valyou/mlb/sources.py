"""Files used by the MLB build, fetched through the shared allow-listed fetcher."""

from __future__ import annotations

from valyou.ingest.sources import SourceFile, SourceSpec, _kaggle
from valyou.mlb.reference import STATS_FIRST_SEASON

RETRO = "https://www.retrosheet.org/downloads/"
CHADWICK = "https://raw.githubusercontent.com/chadwickbureau/register/master/data/"
RETROSHEET_NOTICE = (
    "The information used here was obtained free of charge from and is copyrighted by Retrosheet. "
    "Interested parties may contact Retrosheet at www.retrosheet.org."
)


def mlb_sources(last_season: int) -> dict[str, SourceSpec]:
    return {
        "retrosheet_csvs": SourceSpec(
            "retrosheet_csvs",
            "Retrosheet play-by-play and box scores (regular-season plays, batting, pitching, players)",
            "https://www.retrosheet.org/downloads/othercsvs.html",
            "Free to use for any purpose with Retrosheet's notice shown: " + RETROSHEET_NOTICE,
            tuple(
                SourceFile(f"{y}csvs.zip", f"{RETRO}{y}/{y}csvs.zip")
                for y in range(STATS_FIRST_SEASON, last_season + 1)
            ),
        ),
        "chadwick_register": SourceSpec(
            "chadwick_register",
            "Chadwick Baseball Bureau register (player ids, names, birth dates, debut seasons)",
            "https://github.com/chadwickbureau/register",
            "Open Data Commons Attribution License (ODC-By 1.0), Chadwick Baseball Bureau",
            tuple(SourceFile(f"people-{c}.csv", f"{CHADWICK}people-{c}.csv") for c in "0123456789abcdef"),
        ),
        "mlb_salaries": SourceSpec(
            "mlb_salaries",
            "MLB player salaries 2011-2024 (Kaggle: christophertreasure, compiled from Spotrac)",
            "https://www.kaggle.com/datasets/christophertreasure/mlb-player-salaries-2011-2024",
            "No licence stated; figures compiled from public reporting. Downloaded at build time, never committed or redistributed.",
            (_kaggle("christophertreasure", "mlb-player-salaries-2011-2024", "mlb_salary_data.csv"),),
            requires_kaggle=True,
        ),
    }
