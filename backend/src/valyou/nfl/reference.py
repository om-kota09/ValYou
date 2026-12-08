"""Fixed NFL reference values: salary caps, schedule length and the declared valuation rules."""

from __future__ import annotations

from datetime import date

# League-announced salary cap per team, in dollars. Each figure sits 1-4% below the cap implied by
# OverTheCap's cap numbers and cap percentages, which use teams' adjusted caps (carryover included).
NFL_SALARY_CAP: dict[int, float] = {
    2013: 123_000_000,
    2014: 133_000_000,
    2015: 143_280_000,
    2016: 155_270_000,
    2017: 167_000_000,
    2018: 177_200_000,
    2019: 188_200_000,
    2020: 198_200_000,
    2021: 182_500_000,  # lowered after the 2020 revenue shortfall
    2022: 208_200_000,
    2023: 224_800_000,
    2024: 255_400_000,
    2025: 279_200_000,
    2026: 301_200_000,  # NFL announcement, February 2026
}

FIRST_SEASON = 2013  # snap counts start in 2013
TEAMS = 32


def scheduled_games(season: int) -> int:
    return 17 if season >= 2021 else 16


def current_season(today: date | None = None) -> int:
    """NFL seasons are named by the year they start in; a new one starts in September."""
    today = today or date.today()
    return today.year if today.month >= 9 else today.year - 1


# Positions whose plays credit one player in public play-by-play: the passer, the ball carrier and
# the targeted receiver. Everyone else on the field is not credited individually.
VALUED_POSITIONS = ("QB", "RB", "WR", "TE")

# Starters per position across the league; players beyond this, by plays, set replacement level.
STARTERS = {"QB": 32, "RB": 32, "WR": 96, "TE": 32}
# A player needs this many plays in a season to join the position's pool.
MIN_PLAYS = {"QB": 50, "RB": 30, "WR": 20, "TE": 20}

# OverTheCap's contract positions, grouped to match the play-data positions.
OTC_POSITION_GROUP = {
    "QB": "QB",
    "RB": "RB",
    "FB": "RB",
    "WR": "WR",
    "TE": "TE",
    "LT": "OL",
    "LG": "OL",
    "C": "OL",
    "RG": "OL",
    "RT": "OL",
    "IDL": "DL",
    "ED": "DL",
    "LB": "LB",
    "CB": "DB",
    "S": "DB",
    "K": "ST",
    "P": "ST",
    "LS": "ST",
}
