"""League rules and constants for the MLB build."""

from __future__ import annotations

from datetime import date

FIRST_SEASON = 2011  # first season with salaries; 2010 is fetched for previous-season features
STATS_FIRST_SEASON = FIRST_SEASON - 1
TEAMS = 30

# Hitters are valued within their main fielding position, pitchers within their role, so each
# pool's pay is split only among players who do the same job.
HITTER_POSITIONS = ("C", "1B", "2B", "3B", "SS", "OF", "DH")
PITCHER_ROLES = ("SP", "RP")
VALUED_POSITIONS = HITTER_POSITIONS + PITCHER_ROLES

# Regulars per position across the league: one per team at each infield spot and catcher, three
# outfielders, five starting pitchers and eight relievers. Players beyond these counts set the
# replacement level.
STARTERS = {"C": 30, "1B": 30, "2B": 30, "3B": 30, "SS": 30, "OF": 90, "SP": 150, "RP": 240}
MIN_PA = 100  # plate appearances for a hitter to be valued
MIN_BF = {"SP": 150, "RP": 80}  # batters faced for a pitcher to be valued


def dh_starters(season: int) -> int:
    """The designated hitter was American League only until 2022."""
    return 30 if season >= 2022 else 15


def starters(position: str, season: int) -> int:
    return dh_starters(season) if position == "DH" else STARTERS[position]


def scheduled_games(season: int) -> int:
    return 60 if season == 2020 else 162


def current_season(today: date | None = None) -> int:
    """Retrosheet publishes a season after it ends; try this year from November, else last year."""
    today = today or date.today()
    return today.year if today.month >= 11 else today.year - 1


# Salary-file team codes to Retrosheet's.
TEAM_CODES = {
    "ARI": "ARI", "ATL": "ATL", "BAL": "BAL", "BOS": "BOS", "CHC": "CHN", "CHW": "CHA", "CIN": "CIN",
    "CLE": "CLE", "COL": "COL", "DET": "DET", "HOU": "HOU", "KC": "KCA", "LAA": "ANA", "LAD": "LAN",
    "MIA": "MIA", "MIL": "MIL", "MIN": "MIN", "NYM": "NYN", "NYY": "NYA", "OAK": "OAK", "PHI": "PHI",
    "PIT": "PIT", "SD": "SDN", "SEA": "SEA", "SF": "SFN", "STL": "SLN", "TB": "TBA", "TEX": "TEX",
    "TOR": "TOR", "WSH": "WAS",
}  # fmt: skip

# Retrosheet's club codes as most readers know them (LAN -> LAD); stored data keeps Retrosheet's.
DISPLAY_TEAM = {retro: common for common, retro in TEAM_CODES.items()} | {"FLO": "FLA", "ATH": "ATH"}


def display_team(code: str | None) -> str | None:
    return DISPLAY_TEAM.get(code, code) if code else code


# Salaries the salary file reports correctly but that read wrong without context, by Retrosheet id
# and season. Ohtani's 10-year, $700M deal (signed December 2023) pays $2M a season through 2033
# and defers $68M a season to 2034-2043; MLB counts it as about $46M a year for the luxury tax.
_OHTANI = (
    "His contract pays $2M a season and defers the other $68M until 2034-2043. Counting the deferred "
    "money at today's value, MLB treats it as about $46M a year."
)
SALARY_NOTES: dict[tuple[str, int], str] = {("ohtas001", y): _OHTANI for y in range(2024, 2034)}
