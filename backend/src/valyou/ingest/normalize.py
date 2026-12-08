"""Raw-to-normalized transformations. Pure functions over DataFrames so they can be tested
without a database. Rows that cannot be normalized are returned as quarantine records."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def name_key(name: str, *, drop_suffix: bool = False) -> str:
    """Fold accents, case and punctuation. Suffixes (Jr., II) are kept by default because they
    distinguish real people (Gary Payton vs Gary Payton II); callers may drop them only as a
    fallback when the result is still unique."""
    if not isinstance(name, str):
        return ""
    s = unicodedata.normalize("NFKD", name)
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = s.replace(".", "").replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    parts = [p for p in s.split() if p]
    if drop_suffix:
        parts = [p for p in parts if p not in SUFFIXES]
    return " ".join(parts)


def parse_minutes(value) -> float | None:
    """'MM:SS' -> float minutes. Missing stays None (did not play), never 0."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    s = str(value).strip()
    if not s:
        return None
    if ":" in s:
        mm, ss = s.split(":", 1)
        try:
            return int(mm) + int(ss) / 60.0
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def classify_status(comment, minutes: float | None) -> str:
    """Map the box-score comment to an availability category.

    Only the reported category is kept (coach's decision, injury/illness, rest, personal,
    suspension). Body-part detail in the source text is deliberately not stored or shown:
    ValYou does not infer or display medical diagnoses.
    """
    if minutes is not None and minutes > 0:
        return "played"
    c = str(comment or "").strip().lower()
    if not c:
        # Row present with zero/absent minutes and no comment: listed but did not play.
        return "played" if minutes == 0 else "dnp_unspecified"
    if "suspension" in c:
        return "out_suspension"
    if "coach" in c:
        return "dnp_coach"
    if "rest" in c and "restrict" not in c:
        return "out_rest"
    if "personal" in c or "family" in c or "birth" in c:
        return "out_personal"
    if c.startswith("dnp"):
        # "DNP - Injury/Illness" and other DNP reasons that are not coach's decisions
        return "out_injury_illness" if ("injur" in c or "ill" in c) else "dnp_unspecified"
    if c.startswith("dnd") or c.startswith("nwt") or c.startswith("not with team"):
        if "not with team" in c or c in ("nwt", "nwt -"):
            return "out_other"
        return (
            "out_injury_illness"
            if not any(k in c for k in ("health_and_safety", "protocol"))
            else "out_other"
        )
    return "out_other"


def game_type_from_id(game_id: int) -> str:
    s = str(int(game_id)).zfill(10)
    return {
        "1": "preseason",
        "2": "regular",
        "3": "allstar",
        "4": "playoff",
        "5": "playin",
        "6": "cup_final",
    }.get(s[2], "other")


@dataclass
class Normalized:
    frame: pd.DataFrame
    quarantine: list[dict] = field(default_factory=list)


BOX_COLUMNS = {
    "fieldGoalsMade": "fgm",
    "fieldGoalsAttempted": "fga",
    "threePointersMade": "fg3m",
    "threePointersAttempted": "fg3a",
    "freeThrowsMade": "ftm",
    "freeThrowsAttempted": "fta",
    "reboundsOffensive": "oreb",
    "reboundsDefensive": "dreb",
    "assists": "ast",
    "steals": "stl",
    "blocks": "blk",
    "turnovers": "tov",
    "foulsPersonal": "pf",
    "points": "pts",
    "plusMinusPoints": "plus_minus",
}


def normalize_player_box(raw: pd.DataFrame, source_file: str) -> Normalized:
    q: list[dict] = []
    df = raw.copy()
    df["minutes_f"] = [parse_minutes(v) for v in df["minutes"]]
    df["status"] = [classify_status(c, m) for c, m in zip(df["comment"], df["minutes_f"], strict=True)]
    played = df["status"].eq("played")
    out = pd.DataFrame(
        {
            "game_id": df["gameId"].astype("int64"),
            "person_id": df["personId"].astype("int64"),
            "person_name": df["personName"].astype(str),
            "team_id": df["teamId"].astype("int64"),
            "team_tricode": df["teamTricode"].astype(str),
            "team_city": df["teamCity"].astype(str),
            "team_name": df["teamName"].astype(str),
            "season_id": df["season_year"].astype(str),
            "game_date": pd.to_datetime(df["game_date"]).dt.date,
            "status": df["status"],
            "started": np.where(played, df["position"].notna(), None),
            "position": df["position"],
            "minutes": np.where(played, df["minutes_f"], np.nan),
        }
    )
    out["game_type"] = out["game_id"].map(game_type_from_id)
    for src, dst in BOX_COLUMNS.items():
        # Stats exist only for players who played; otherwise NULL (unobserved), not zero.
        out[dst] = np.where(played, pd.to_numeric(df[src], errors="coerce"), np.nan)

    # Validation: made <= attempted, non-negative minutes, plausible minutes.
    bad = (
        (out["fgm"] > out["fga"])
        | (out["fg3m"] > out["fg3a"])
        | (out["ftm"] > out["fta"])
        | (out["fg3a"] > out["fga"])
        | (out["minutes"] < 0)
        | (out["minutes"] > 70)
    )
    for _, r in out[bad].iterrows():
        q.append(
            {
                "source_file": source_file,
                "reason": "box_score_inconsistent",
                "row_ref": f"game={r.game_id} person={r.person_id}",
                "payload": {k: (None if pd.isna(v) else str(v)) for k, v in r.items()},
            }
        )
    out = out[~bad]
    dup = out.duplicated(["game_id", "person_id"], keep="first")
    for _, r in out[dup].iterrows():
        q.append(
            {
                "source_file": source_file,
                "reason": "duplicate_player_game",
                "row_ref": f"game={r.game_id} person={r.person_id}",
                "payload": {},
            }
        )
    out = out[~dup].reset_index(drop=True)
    return Normalized(out, q)


def normalize_team_totals(raw: pd.DataFrame, source_file: str) -> Normalized:
    """Team game totals -> one row per team-game with opponent and a possession estimate.

    Possessions are estimated as the average of both teams' FGA + 0.44*FTA - OREB + TOV,
    a documented box-score estimate (not tracked possessions).
    """
    df = pd.DataFrame(
        {
            "game_id": raw["GAME_ID"].astype("int64"),
            "team_id": raw["TEAM_ID"].astype("int64"),
            "team_tricode": raw["TEAM_ABBREVIATION"].astype(str),
            "season_id": raw["SEASON_YEAR"].astype(str),
            "game_date": pd.to_datetime(raw["GAME_DATE"]).dt.date,
            "matchup": raw["MATCHUP"].astype(str),
            "won": raw["WL"].map({"W": True, "L": False}),
            "minutes": pd.to_numeric(raw["MIN"], errors="coerce"),
            "pts": pd.to_numeric(raw["PTS"], errors="coerce"),
            "fga": pd.to_numeric(raw["FGA"], errors="coerce"),
            "fta": pd.to_numeric(raw["FTA"], errors="coerce"),
            "oreb": pd.to_numeric(raw["OREB"], errors="coerce"),
            "dreb": pd.to_numeric(raw["DREB"], errors="coerce"),
            "tov": pd.to_numeric(raw["TOV"], errors="coerce"),
            "plus_minus": pd.to_numeric(raw["PLUS_MINUS"], errors="coerce"),
        }
    )
    df["is_home"] = df["matchup"].str.contains(" vs. ", regex=False)
    return _finish_team_totals(df, source_file)


def _finish_team_totals(df: pd.DataFrame, source_file: str) -> Normalized:
    """Shared tail of the team-totals normalizers: dedupe, pair opponents, estimate possessions."""
    q: list[dict] = []
    df["game_type"] = df["game_id"].map(game_type_from_id)
    dup = df.duplicated(["game_id", "team_id"], keep="first")
    for _, r in df[dup].iterrows():
        q.append(
            {
                "source_file": source_file,
                "reason": "duplicate_team_game",
                "row_ref": f"game={r.game_id} team={r.team_id}",
                "payload": {},
            }
        )
    df = df[~dup]
    counts = df.groupby("game_id")["team_id"].transform("count")
    for _, r in df[counts != 2].iterrows():
        q.append(
            {
                "source_file": source_file,
                "reason": "game_without_two_teams",
                "row_ref": f"game={r.game_id} team={r.team_id}",
                "payload": {},
            }
        )
    df = df[counts == 2].copy()
    opp = df[["game_id", "team_id", "pts", "fga", "fta", "oreb", "tov"]].rename(
        columns={
            "team_id": "opponent_team_id",
            "pts": "opp_pts",
            "fga": "o_fga",
            "fta": "o_fta",
            "oreb": "o_oreb",
            "tov": "o_tov",
        }
    )
    df = df.merge(opp, on="game_id")
    df = df[df["team_id"] != df["opponent_team_id"]].copy()
    own = df["fga"] + 0.44 * df["fta"] - df["oreb"] + df["tov"]
    other = df["o_fga"] + 0.44 * df["o_fta"] - df["o_oreb"] + df["o_tov"]
    df["possessions_est"] = 0.5 * (own + other)
    df = df.drop(columns=["o_fga", "o_fta", "o_oreb", "o_tov"]).reset_index(drop=True)
    return Normalized(df, q)


def normalize_salaries(raw: pd.DataFrame, source_file: str) -> Normalized:
    q: list[dict] = []
    df = raw.copy()
    df = df.rename(columns={"name": "player_name"})
    df["season_end_year"] = pd.to_numeric(df["season"], errors="coerce")
    df["amount"] = pd.to_numeric(df["salary"], errors="coerce")
    bad = df["season_end_year"].isna() | df["amount"].isna() | (df["amount"] <= 0) | df["player_name"].isna()
    for _, r in df[bad].iterrows():
        q.append(
            {
                "source_file": source_file,
                "reason": "salary_unparseable",
                "row_ref": str(r.get("player_name")),
                "payload": {k: str(v) for k, v in r.items()},
            }
        )
    df = df[~bad].copy()
    df["season_end_year"] = df["season_end_year"].astype(int)
    df["season_id"] = df["season_end_year"].map(lambda y: f"{y - 1}-{str(y)[-2:]}")
    df["team_label"] = df["team"].astype(str).str.strip()
    df["position"] = df["position"].astype(str).str.strip()
    df["name_key"] = df["player_name"].map(name_key)
    return Normalized(
        df[["player_name", "name_key", "team_label", "position", "season_id", "amount"]].reset_index(
            drop=True
        ),
        q,
    )


def normalize_raptor(raw: pd.DataFrame, source: str) -> pd.DataFrame:
    df = pd.DataFrame(
        {
            "bbref_id": raw["player_id"].astype(str),
            "player_name": raw["player_name"].astype(str),
            "season_id": raw["season"].astype(int).map(lambda y: f"{y - 1}-{str(y)[-2:]}"),
            "minutes": pd.to_numeric(raw["mp"], errors="coerce"),
            "possessions": pd.to_numeric(raw["poss"], errors="coerce"),
            "offense": pd.to_numeric(raw["raptor_offense"], errors="coerce"),
            "defense": pd.to_numeric(raw["raptor_defense"], errors="coerce"),
            "total": pd.to_numeric(raw["raptor_total"], errors="coerce"),
            "war_reg_season": pd.to_numeric(raw["war_reg_season"], errors="coerce"),
        }
    )
    df["source"] = source
    df["name_key"] = df["player_name"].map(name_key)
    return df


# --- Kaggle sources (2024-25 onward box scores, 2020-21 onward salaries) -----------------------

NBA_TEAM_TRICODES = {
    1610612737: "ATL", 1610612738: "BOS", 1610612739: "CLE", 1610612740: "NOP", 1610612741: "CHI",
    1610612742: "DAL", 1610612743: "DEN", 1610612744: "GSW", 1610612745: "HOU", 1610612746: "LAC",
    1610612747: "LAL", 1610612748: "MIA", 1610612749: "MIL", 1610612750: "MIN", 1610612751: "BKN",
    1610612752: "NYK", 1610612753: "ORL", 1610612754: "IND", 1610612755: "PHI", 1610612756: "PHX",
    1610612757: "POR", 1610612758: "SAC", 1610612759: "SAS", 1610612760: "OKC", 1610612761: "TOR",
    1610612762: "UTA", 1610612763: "MEM", 1610612764: "WAS", 1610612765: "DET", 1610612766: "CHA",
}  # fmt: skip

# Basketball-Reference team codes -> team nickname, so salary team labels match box-score team names.
BBREF_TEAM_NICKNAMES = {
    "ATL": "Hawks", "BOS": "Celtics", "BRK": "Nets", "CHO": "Hornets", "CHI": "Bulls",
    "CLE": "Cavaliers", "DAL": "Mavericks", "DEN": "Nuggets", "DET": "Pistons", "GSW": "Warriors",
    "HOU": "Rockets", "IND": "Pacers", "LAC": "Clippers", "LAL": "Lakers", "MEM": "Grizzlies",
    "MIA": "Heat", "MIL": "Bucks", "MIN": "Timberwolves", "NOP": "Pelicans", "NYK": "Knicks",
    "OKC": "Thunder", "ORL": "Magic", "PHI": "76ers", "PHO": "Suns", "POR": "Trail Blazers",
    "SAC": "Kings", "SAS": "Spurs", "TOR": "Raptors", "UTA": "Jazz", "WAS": "Wizards",
}  # fmt: skip

EOIN_FIRST_SEASON = "2024-25"  # earlier seasons keep the NocturneBear files
SALARY_KAGGLE_FIRST_SEASON = "2020-21"  # earlier seasons keep the erikgregorywebb file
EOIN_PLAYER_COLUMNS = [
    "firstName", "lastName", "personId", "gameId", "gameDateTimeEst", "playerteamCity",
    "playerteamName", "playerteamId", "numMinutes", "comment", "startingPosition", *BOX_COLUMNS,
]  # fmt: skip
EOIN_TEAM_COLUMNS = [
    "gameId", "gameDateTimeEst", "teamId", "home", "win", "teamScore", "numMinutes",
    "fieldGoalsAttempted", "freeThrowsAttempted", "reboundsOffensive", "reboundsDefensive",
    "turnovers", "plusMinusPoints",
]  # fmt: skip


def season_from_game_id(game_id) -> str:
    """NBA game ids carry the season start year in digits 4-5: 0022400001 -> 2024-25,
    0024600001 -> 1946-47 (the league's first season, so 46-99 are 1900s)."""
    yy = int(str(int(game_id)).zfill(10)[3:5])
    start = (1900 if yy >= 46 else 2000) + yy
    return f"{start}-{str(start + 1)[-2:]}"


def read_eoin_csv(path, usecols: list[str], team_col: str, first_season: str) -> pd.DataFrame:
    """Stream the all-history file, keeping NBA regular-season and playoff games from `first_season`."""
    parts = []
    for chunk in pd.read_csv(path, usecols=usecols, chunksize=250_000, low_memory=False):
        ids = chunk["gameId"].astype("int64").astype(str).str.zfill(10)
        keep = (
            ids.str[2].isin(["2", "4"])
            & ids.str[3:5].str.isdigit()
            & (ids.str[:3] != "000")
            & chunk[team_col].isin(NBA_TEAM_TRICODES)
        )
        chunk = chunk[keep]
        chunk = chunk[chunk["gameId"].map(season_from_game_id) >= first_season]
        parts.append(chunk)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=usecols)


def normalize_eoin_player_box(raw: pd.DataFrame, source_file: str) -> Normalized:
    """Map the Kaggle PlayerStatistics layout onto the NBA box-score layout, then reuse its checks."""
    first = raw["firstName"].fillna("").astype(str).str.strip()
    last = raw["lastName"].fillna("").astype(str).str.strip()
    pos = raw["startingPosition"].where(raw["startingPosition"].fillna("").astype(str).str.strip() != "")
    mapped = pd.DataFrame(
        {
            "gameId": raw["gameId"],
            "personId": raw["personId"],
            "personName": (first + " " + last).str.strip(),
            "teamId": raw["playerteamId"],
            "teamTricode": raw["playerteamId"].map(NBA_TEAM_TRICODES),
            "teamCity": raw["playerteamCity"],
            "teamName": raw["playerteamName"],
            "season_year": raw["gameId"].map(season_from_game_id),
            "game_date": pd.to_datetime(raw["gameDateTimeEst"]).dt.date,
            "minutes": raw["numMinutes"],
            "comment": raw["comment"],
            "position": pos,
            **{c: raw[c] for c in BOX_COLUMNS},
        }
    )
    return normalize_player_box(mapped, source_file)


def normalize_eoin_team_totals(raw: pd.DataFrame, source_file: str) -> Normalized:
    """Kaggle TeamStatistics -> the team-totals layout. Its minutes are player-minutes (240 per
    regulation game), so they are divided by 5 to match game minutes."""
    df = pd.DataFrame(
        {
            "game_id": raw["gameId"].astype("int64"),
            "team_id": raw["teamId"].astype("int64"),
            "team_tricode": raw["teamId"].map(NBA_TEAM_TRICODES),
            "season_id": raw["gameId"].map(season_from_game_id),
            "game_date": pd.to_datetime(raw["gameDateTimeEst"]).dt.date,
            "matchup": "",
            "won": raw["win"].map({1: True, 0: False}),
            "minutes": pd.to_numeric(raw["numMinutes"], errors="coerce") / 5.0,
            "pts": pd.to_numeric(raw["teamScore"], errors="coerce"),
            "fga": pd.to_numeric(raw["fieldGoalsAttempted"], errors="coerce"),
            "fta": pd.to_numeric(raw["freeThrowsAttempted"], errors="coerce"),
            "oreb": pd.to_numeric(raw["reboundsOffensive"], errors="coerce"),
            "dreb": pd.to_numeric(raw["reboundsDefensive"], errors="coerce"),
            "tov": pd.to_numeric(raw["turnovers"], errors="coerce"),
            "plus_minus": pd.to_numeric(raw["plusMinusPoints"], errors="coerce"),
        }
    )
    df["is_home"] = raw["home"].astype(int).eq(1).values
    return _finish_team_totals(df, source_file)


def repair_mojibake(name):
    """Undo UTF-8 text that was decoded as Latin-1 upstream ("JokiÄ" -> "Jokić").

    Only a string that round-trips exactly is changed, so correctly encoded names stay as they are.
    """
    if not isinstance(name, str) or name.isascii():
        return name
    try:
        return name.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name


def normalize_kaggle_salaries(
    historical: pd.DataFrame, contracts: pd.DataFrame, source_file: str, last_season: str = "2025-26"
) -> Normalized:
    """Kaggle salary history (season = end year) plus contracted amounts -> salary layout.

    The contracts table has one ``salary_YYYY_YY`` column per season. Columns up to ``last_season``
    (the latest season with box scores) are this season's or past salaries; later ones are future
    commitments and are loaded separately. Where the history table already has a player-season, it
    wins. Only seasons from SALARY_KAGGLE_FIRST_SEASON are kept; earlier seasons stay with the
    original salary source so the two never disagree on the same player-season.
    """
    hist = pd.DataFrame(
        {
            "name": historical["player_name"],
            "season": historical["season"],
            "salary": historical["salary"],
            "team": historical["team_abbr"].map(BBREF_TEAM_NICKNAMES).fillna(historical["team_abbr"]),
            "position": historical["position"].fillna(""),
        }
    )
    parts = []
    for col in sorted(c for c in contracts.columns if re.fullmatch(r"salary_\d{4}_\d{2}", c)):
        season_id = f"{col[7:11]}-{col[12:14]}"
        if season_id > last_season:
            continue
        cur = contracts[pd.to_numeric(contracts[col], errors="coerce") > 0]
        parts.append(
            pd.DataFrame(
                {
                    "name": cur["player_name"].map(repair_mojibake),
                    "season": int(col[7:11]) + 1,
                    "salary": cur[col],
                    "team": cur["team_abbr"].map(BBREF_TEAM_NICKNAMES).fillna(cur["team_abbr"]),
                    "position": "",
                }
            )
        )
    cur = pd.concat(parts, ignore_index=True) if parts else hist.iloc[0:0]
    seen = set(zip(hist["name"], hist["season"], strict=True))
    cur = cur[[(n, s) not in seen for n, s in zip(cur["name"], cur["season"], strict=True)]]
    both = pd.concat([hist, cur], ignore_index=True)
    # The same player listed twice with the same amount (for example on two rosters) is one record.
    both = both.drop_duplicates(["name", "season", "salary"])
    n = normalize_salaries(both, source_file)
    n.frame = n.frame[n.frame.season_id >= SALARY_KAGGLE_FIRST_SEASON].reset_index(drop=True)
    return n


AWARD_NAMES = {"mvp", "dpoy", "roy", "smoy", "mip", "clutch_poy"}


def _end_year_to_season(y: int) -> str:
    return f"{y - 1}-{str(y)[-2:]}"


def normalize_accolades(all_star: pd.DataFrame, teams: pd.DataFrame, awards: pd.DataFrame) -> pd.DataFrame:
    """Season honors -> one row per (bbref id, season, kind, detail), NBA only.

    Columns: bbref_id, player_name, name_key, season_id, kind, detail, vote_share, won.
    All-League rows for "others receiving votes" (ORV) are dropped: only named teams count.
    """
    star = all_star[all_star["lg"].astype(str).str.upper() == "NBA"]
    star = pd.DataFrame(
        {
            "bbref_id": star["player_id"],
            "player_name": star["player"],
            "season": star["season"],
            "kind": "all_star",
            "detail": "selected",
            "vote_share": np.nan,
            "won": True,
        }
    )
    t = teams[teams["lg"].astype(str).str.upper() == "NBA"].copy()
    t["kind"] = t["type"].astype(str).str.lower().str.replace("-", "_", regex=False)
    t["detail"] = (
        t["number_tm"]
        .astype(str)
        .map({"1st": "1st", "1T": "1st", "2nd": "2nd", "2T": "2nd", "3rd": "3rd", "3T": "3rd"})
    )
    t = t[t["kind"].isin(["all_nba", "all_defense", "all_rookie"]) & t["detail"].notna()]
    t = pd.DataFrame(
        {
            "bbref_id": t["player_id"],
            "player_name": t["player"],
            "season": t["season"],
            "kind": t["kind"],
            "detail": t["detail"],
            "vote_share": pd.to_numeric(t["share"], errors="coerce"),
            "won": True,
        }
    )
    a = awards.copy()
    parts = a["award"].astype(str).str.lower().str.split(" ", n=1, expand=True)
    a["lg"], a["detail"] = parts[0], parts[1]
    a = a[(a["lg"] == "nba") & a["detail"].isin(AWARD_NAMES)]
    a = pd.DataFrame(
        {
            "bbref_id": a["player_id"],
            "player_name": a["player"],
            "season": a["season"],
            "kind": "award",
            "detail": a["detail"],
            "vote_share": pd.to_numeric(a["share"], errors="coerce"),
            "won": a["winner"].astype(str).str.lower().isin(["t", "true", "1"]),
        }
    )
    out = pd.concat([star, t, a], ignore_index=True)
    out["season"] = pd.to_numeric(out["season"], errors="coerce")
    out = out.dropna(subset=["season", "bbref_id", "player_name"])
    out["season_id"] = out["season"].astype(int).map(_end_year_to_season)
    out["player_name"] = out["player_name"].map(repair_mojibake)
    out["name_key"] = out["player_name"].map(name_key)
    # Two imports of the same table overlap in recent seasons; keep one row per honor.
    out = out.drop_duplicates(["bbref_id", "season_id", "kind", "detail"])
    return out[
        ["bbref_id", "player_name", "name_key", "season_id", "kind", "detail", "vote_share", "won"]
    ].reset_index(drop=True)
