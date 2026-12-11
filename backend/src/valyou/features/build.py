"""Point-in-time feature construction.

Every function takes an explicit as-of cutoff and only reads game rows dated on or before it.
Counting stats are pooled over the window before rates are formed (no averaging of per-game
percentages). Rates are per 100 on-court possessions, where on-court possessions are the
team's box-score possession estimate scaled by the player's share of game minutes; this is an
estimate, not tracked possessions.

Recent evidence is blended with a prior using pseudo-counts: prior_rate * k possessions are
added to the window's counts. k is estimated on earlier seasons (see features/shrinkage.py).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

FEATURE_VERSION = "fv1"

COUNT_COLS = [
    "pts",
    "fgm",
    "fga",
    "fg3m",
    "fg3a",
    "ftm",
    "fta",
    "oreb",
    "dreb",
    "ast",
    "stl",
    "blk",
    "tov",
    "pf",
    "plus_minus",
]

# name -> (definition, unit, kind) ; kind: measured | estimated_proxy
FEATURE_DEFINITIONS: dict[str, tuple[str, str, str]] = {
    "pts_100": ("Points per 100 on-court possessions", "points/100 poss", "estimated_proxy"),
    "usage_100": (
        "FGA + 0.44*FTA + TOV per 100 on-court possessions (scoring/creation burden proxy)",
        "plays/100 poss",
        "estimated_proxy",
    ),
    "ts_pct": ("True shooting: PTS / (2*(FGA+0.44*FTA)), pooled", "ratio", "measured"),
    "fg3a_rate": ("Share of field-goal attempts that are threes, pooled", "ratio", "measured"),
    "fg3_pct": (
        "Three-point percentage, pooled; limited proxy for shooting threat, not 'gravity'",
        "ratio",
        "measured",
    ),
    "ft_rate": ("FTA / FGA, pooled (free-throw generation)", "ratio", "measured"),
    "ast_100": ("Assists per 100 on-court possessions", "ast/100 poss", "estimated_proxy"),
    "tov_100": ("Turnovers per 100 on-court possessions", "tov/100 poss", "estimated_proxy"),
    "oreb_100": ("Offensive rebounds per 100 on-court possessions", "reb/100 poss", "estimated_proxy"),
    "dreb_100": ("Defensive rebounds per 100 on-court possessions", "reb/100 poss", "estimated_proxy"),
    "stl_100": (
        "Steals per 100 on-court possessions (limited defensive signal)",
        "stl/100 poss",
        "estimated_proxy",
    ),
    "blk_100": (
        "Blocks per 100 on-court possessions (limited defensive signal)",
        "blk/100 poss",
        "estimated_proxy",
    ),
    "pf_100": ("Personal fouls per 100 on-court possessions", "pf/100 poss", "estimated_proxy"),
    "pm_100": (
        "Raw on-court plus-minus per 100 possessions (not adjusted for teammates/opponents)",
        "points/100 poss",
        "estimated_proxy",
    ),
    "mpg": ("Minutes per game played", "minutes", "measured"),
    "start_share": ("Share of played games started", "ratio", "measured"),
    "availability": (
        "(Played + coach DNP) / games on the box score (rostered), blended with a league prior",
        "ratio",
        "measured",
    ),
    "experience": (
        "Prior seasons with a game in the dataset (left-censored at 2010-11)",
        "seasons",
        "measured",
    ),
    "experience_censored": (
        "1 if the player already appeared in 2010-11, the first season in the dataset",
        "flag",
        "measured",
    ),
    "no_prior": ("1 if the player had no games in the 365 days before the window", "flag", "measured"),
    "shot_missing": (
        "1 if no shot attempts in blended evidence (shooting features unavailable)",
        "flag",
        "measured",
    ),
}
MODEL_FEATURES = [k for k in FEATURE_DEFINITIONS]

UNAVAILABLE_CONCEPTS = [
    ("Lineup/stint adjusted plus-minus (RAPM)", "No play-by-play or stint data in the bundled sources."),
    ("Rim protection, contests, matchup difficulty", "Requires player-tracking data, not available."),
    (
        "Shot creation / off-ball spacing",
        "Requires tracking or play-type data; only 3PA rate and 3P% proxies exist.",
    ),
    ("Age", "Birth dates are not present in the bundled sources; experience-in-dataset is used instead."),
    ("Leadership, locker-room presence", "Unmeasured by design."),
    ("Contract terms (signing date, options, guarantees)", "No permitted contract-level source is bundled."),
]


@dataclass(frozen=True)
class ShrinkageParams:
    k_box: float = 1500.0  # pseudo-possessions for box-score rates
    k_pm: float = 6000.0  # pseudo-possessions for plus-minus
    k_prior_league: float = 1000.0  # prior's own shrinkage toward league average
    avail_prior_games: float = 20.0
    k_minutes_games: float = 10.0
    source: str = "default"
    evidence: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            k: getattr(self, k)
            for k in (
                "k_box",
                "k_pm",
                "k_prior_league",
                "avail_prior_games",
                "k_minutes_games",
                "source",
                "evidence",
            )
        }


def logs_fingerprint(logs: pd.DataFrame) -> str:
    return hashlib.sha256(
        pd.util.hash_pandas_object(logs[["game_id", "player_id"]], index=False).values.tobytes()
    ).hexdigest()[:12]


def prepare_logs(player_logs: pd.DataFrame, team_logs: pd.DataFrame) -> pd.DataFrame:
    """Attach team possession estimates and compute on-court possessions per player-game."""
    t = team_logs[["game_id", "team_id", "possessions_est", "minutes"]].rename(
        columns={"minutes": "team_minutes"}
    )
    df = player_logs.merge(t, on=["game_id", "team_id"], how="left")
    df["game_date"] = pd.to_datetime(df["game_date"])
    played = df["status"].eq("played")
    share = df["minutes"] / df["team_minutes"].where(df["team_minutes"] > 0)
    df["on_poss"] = np.where(played, df["possessions_est"] * share, np.nan)
    df["played"] = played.astype(int)
    df["dnp_coach"] = df["status"].eq("dnp_coach").astype(int)
    df["out"] = df["status"].str.startswith("out_").astype(int) | df["status"].eq("dnp_unspecified").astype(
        int
    )
    df["started_i"] = (df["started"].fillna(False).astype(bool) & played).astype(int)
    return df


def _sums(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("player_id")
    agg = g[COUNT_COLS + ["minutes", "on_poss"]].sum(min_count=1)
    agg["games"] = g["played"].sum()
    agg["rostered"] = g["played"].size()
    agg["dnp_coach"] = g["dnp_coach"].sum()
    agg["out"] = g["out"].sum()
    agg["starts"] = g["started_i"].sum()
    for c in COUNT_COLS + ["minutes", "on_poss"]:
        agg[c] = agg[c].fillna(0.0)
    return agg


def _rates(s: pd.DataFrame) -> pd.DataFrame:
    """Rates from (possibly pseudo-count-augmented) pooled sums. Zero exposure -> NaN."""
    poss = s["on_poss"].where(s["on_poss"] > 0)
    out = pd.DataFrame(index=s.index)
    per = 100.0 / poss
    out["pts_100"] = s["pts"] * per
    out["usage_100"] = (s["fga"] + 0.44 * s["fta"] + s["tov"]) * per
    tsa = 2 * (s["fga"] + 0.44 * s["fta"])
    out["ts_pct"] = s["pts"] / tsa.where(tsa > 0)
    out["fg3a_rate"] = s["fg3a"] / s["fga"].where(s["fga"] > 0)
    out["fg3_pct"] = s["fg3m"] / s["fg3a"].where(s["fg3a"] > 0)
    out["ft_rate"] = s["fta"] / s["fga"].where(s["fga"] > 0)
    for c in ("ast", "tov", "oreb", "dreb", "stl", "blk", "pf"):
        out[f"{c}_100"] = s[c] * per
    out["pm_100"] = s["plus_minus"] * per
    return out


def league_rates(df: pd.DataFrame) -> pd.Series:
    """Possession-weighted league average per-possession rates for the given rows."""
    tot = df[COUNT_COLS + ["on_poss"]].sum()
    return tot[COUNT_COLS] / tot["on_poss"] if tot["on_poss"] > 0 else pd.Series(0.0, index=COUNT_COLS)


def season_bounds(logs: pd.DataFrame) -> pd.DataFrame:
    reg = logs[logs.game_type == "regular"]
    return reg.groupby("season_id")["game_date"].agg(start="min", end="max")


def features_as_of(
    logs: pd.DataFrame,
    *,
    as_of: date,
    window_start: date | None,
    window_end: date | None = None,
    params: ShrinkageParams,
    player_ids: list[int] | None = None,
    game_types: tuple[str, ...] = ("regular",),
    first_dataset_season: str = "2010-11",
) -> pd.DataFrame:
    """Blended features per player using only games on or before as_of.

    Window evidence: games in [window_start, window_end]. Prior: games in the 365 days before
    window_start (shrunk toward the league average of that period). Returns one row per player
    that has any rostered game in the window or the prior period.
    """
    window_end = min(window_end or as_of, as_of)
    cutoff = pd.Timestamp(as_of)
    in_types = logs.game_type.isin(game_types)
    upto = (logs.game_date <= cutoff) & in_types
    if window_start:
        # Sums only read the window and the 365 days before it, so copy just those rows rather
        # than every game up to the cutoff (a one-player request used to copy all 16 seasons).
        # Experience, which needs a player's first season, is looked up separately below.
        df = logs[upto & (logs.game_date >= pd.Timestamp(window_start) - pd.Timedelta(days=365))]
    else:
        df = logs[upto]
    if player_ids is not None:
        pool_df = df
        df = df[df.player_id.isin(player_ids)]
    else:
        pool_df = df
    ws = pd.Timestamp(window_start) if window_start else df.game_date.min()
    we = pd.Timestamp(window_end)
    win = df[(df.game_date >= ws) & (df.game_date <= we)]
    prior_start = ws - pd.Timedelta(days=365)
    prior = df[(df.game_date >= prior_start) & (df.game_date < ws)]
    prior_league = pool_df[(pool_df.game_date >= prior_start) & (pool_df.game_date < ws)]
    if prior_league.empty:
        prior_league = pool_df[(pool_df.game_date >= ws) & (pool_df.game_date <= we)]
    lg = league_rates(prior_league)

    ws_sum = _sums(win)
    pr_sum = _sums(prior)
    ids = ws_sum.index.union(pr_sum.index)
    ws_sum = ws_sum.reindex(ids, fill_value=0.0)
    pr_sum = pr_sum.reindex(ids, fill_value=0.0)

    # Prior per-possession rates, themselves shrunk toward league average.
    kp = params.k_prior_league
    prior_rate = pd.DataFrame(index=ids)
    for c in COUNT_COLS:
        prior_rate[c] = (pr_sum[c] + lg[c] * kp) / (pr_sum["on_poss"] + kp)
    blended = ws_sum.copy()
    for c in COUNT_COLS:
        k = params.k_pm if c == "plus_minus" else params.k_box
        blended[c] = ws_sum[c] + prior_rate[c] * k
    blended["on_poss"] = ws_sum["on_poss"] + params.k_box
    # plus-minus uses its own pseudo-possession denominator
    pm = (
        (ws_sum["plus_minus"] + prior_rate["plus_minus"] * params.k_pm)
        / (ws_sum["on_poss"] + params.k_pm)
        * 100.0
    )

    feats = _rates(blended)
    feats["pm_100"] = pm

    # Minutes per game played, blended with prior mpg (k in games).
    league_mpg = (
        (prior_league["minutes"].sum() / max(prior_league["played"].sum(), 1))
        if not prior_league.empty
        else 20.0
    )
    prior_mpg = (pr_sum["minutes"] + league_mpg * 3) / (pr_sum["games"] + 3)
    km = params.k_minutes_games
    feats["mpg"] = (ws_sum["minutes"] + prior_mpg * km) / (ws_sum["games"] + km)
    feats["start_share"] = (ws_sum["starts"] + pr_sum["starts"] * 0.5) / (
        ws_sum["games"] + pr_sum["games"] * 0.5
    ).where((ws_sum["games"] + pr_sum["games"]) > 0)
    feats["start_share"] = feats["start_share"].fillna(0.0)

    # Availability: available = played or coach's decision; out_* statuses are unavailable.
    avail_n = ws_sum["games"] + ws_sum["dnp_coach"] + pr_sum["games"] + pr_sum["dnp_coach"]
    rost_n = ws_sum["rostered"] + pr_sum["rostered"]
    lg_avail = 0.9
    a0 = params.avail_prior_games
    feats["availability"] = (avail_n + lg_avail * a0) / (rost_n + a0)

    # Experience in dataset (seasons with a played game strictly before the window's season).
    played_upto = upto & (logs.played == 1)
    if player_ids is not None:
        played_upto &= logs.player_id.isin(player_ids)
    first = (
        logs.loc[played_upto, ["player_id", "season_id"]].groupby("player_id")["season_id"].min().reindex(ids)
    )
    season_of_ws = _season_for_date(ws, df)
    feats["experience"] = [
        max(0, _season_index(season_of_ws) - _season_index(f)) if isinstance(f, str) else 0 for f in first
    ]
    feats["experience_censored"] = (first == first_dataset_season).astype(int).values
    feats["no_prior"] = (pr_sum["games"] == 0).astype(int)
    feats["shot_missing"] = ((ws_sum["fga"] + ws_sum["fta"] + pr_sum["fga"] + pr_sum["fta"]) == 0).astype(int)

    # Exposure metadata (observed only, not pseudo-counts)
    feats["win_games"] = ws_sum["games"].astype(int)
    feats["win_minutes"] = ws_sum["minutes"]
    feats["win_poss"] = ws_sum["on_poss"]
    feats["win_rostered"] = ws_sum["rostered"].astype(int)
    feats["win_out"] = ws_sum["out"].astype(int)
    feats["win_dnp_coach"] = ws_sum["dnp_coach"].astype(int)
    feats["prior_games"] = pr_sum["games"].astype(int)
    feats["prior_minutes"] = pr_sum["minutes"]
    # Observed (unblended) window rates for display
    obs = _rates(ws_sum)
    for c in ("pts_100", "ts_pct", "ast_100", "tov_100", "pm_100", "usage_100"):
        feats[f"obs_{c}"] = obs[c]
    last_team = df.sort_values("game_date").groupby("player_id")["team_id"].last()
    feats["team_id"] = last_team.reindex(ids)
    feats.index.name = "player_id"
    return feats


def _season_index(season_id: str) -> int:
    return int(season_id[:4])


def _season_for_date(ts: pd.Timestamp, df: pd.DataFrame) -> str:
    # NBA seasons start in October; dates Jul-Dec belong to the season starting that year.
    y = ts.year if ts.month >= 7 else ts.year - 1
    return f"{y}-{str(y + 1)[-2:]}"


def season_of(d: date) -> str:
    y = d.year if d.month >= 7 else d.year - 1
    return f"{y}-{str(y + 1)[-2:]}"


def snapshot_dates(bounds: pd.DataFrame, season_id: str) -> list[date]:
    """Fixed schedule of in-season snapshot dates: the 15th of each month plus season end."""
    s, e = bounds.loc[season_id, "start"].date(), bounds.loc[season_id, "end"].date()
    out = []
    d = date(s.year, s.month, 15)
    if d <= s:
        d = (d.replace(day=1) + timedelta(days=32)).replace(day=15)
    while d < e:
        if (d - s).days >= 14:
            out.append(d)
        d = (d.replace(day=1) + timedelta(days=32)).replace(day=15)
    out.append(e)
    return out


def params_hash(p: ShrinkageParams) -> str:
    return hashlib.sha256(
        json.dumps({k: v for k, v in p.to_dict().items() if k != "evidence"}, sort_keys=True).encode()
    ).hexdigest()[:8]
