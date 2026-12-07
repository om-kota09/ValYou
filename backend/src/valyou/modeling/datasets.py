"""Training datasets with explicit cutoffs.

Contribution target (A): FiveThirtyEight RAPTOR total for the *next* season, in points per
100 possessions relative to league average. Features: blended box-score evidence through the
end of the feature season (window = that season, prior = the 365 days before it). Only
modern (tracking-era) RAPTOR seasons, 2013-14 onward, are used as targets. Salary is not a
feature.

Market target (C): reported salary in season s as a share of that season's cap. Features come
from season s-1, so the model describes how contracts in force were priced relative to prior
production (a salary-comparison model; see DECISIONS.md for its limits).
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from valyou.features.accolades import with_accolades
from valyou.features.build import MODEL_FEATURES, ShrinkageParams, features_as_of, season_bounds


def season_features(logs: pd.DataFrame, season_id: str, params: ShrinkageParams) -> pd.DataFrame:
    b = season_bounds(logs)
    s, e = b.loc[season_id, "start"].date(), b.loc[season_id, "end"].date()
    f = features_as_of(logs, as_of=e, window_start=s, window_end=e, params=params)
    f = f[f.win_games > 0].copy()
    f["feature_season"] = season_id
    f["as_of"] = e
    return f


def next_season(sid: str) -> str:
    y = int(sid[:4]) + 1
    return f"{y}-{str(y + 1)[-2:]}"


def prev_season(sid: str) -> str:
    y = int(sid[:4]) - 1
    return f"{y}-{str(y + 1)[-2:]}"


def build_contribution_dataset(
    logs: pd.DataFrame, impact: pd.DataFrame, params: ShrinkageParams, min_target_minutes: float = 250.0
) -> pd.DataFrame:
    seasons = sorted(season_bounds(logs).index)
    modern = impact[impact.source == "raptor_modern"]
    rows = []
    for sid in seasons:
        f = season_features(logs, sid, params).reset_index()
        tgt_season = next_season(sid)
        t = modern[modern.season_id == tgt_season][["player_id", "total", "minutes"]].rename(
            columns={"total": "target", "minutes": "target_minutes"}
        )
        f = f.merge(t, on="player_id", how="left")
        f["target_season"] = tgt_season
        rows.append(f)
    df = pd.concat(rows, ignore_index=True)
    # Realized next-season role and availability (used only for joint residual sampling in
    # simulations and for evaluation, never as features).
    reg = logs[logs.game_type == "regular"]
    nxt = (
        reg.groupby(["season_id", "player_id"])
        .agg(
            next_games=("played", "sum"),
            next_minutes=("minutes", "sum"),
            next_rostered=("played", "size"),
            next_dnp=("dnp_coach", "sum"),
        )
        .reset_index()
        .rename(columns={"season_id": "target_season"})
    )
    df = df.merge(nxt, on=["target_season", "player_id"], how="left")
    df["next_mpg"] = df["next_minutes"] / df["next_games"].where(df["next_games"] > 0)
    df["next_availability"] = (df["next_games"] + df["next_dnp"]) / df["next_rostered"].where(
        df["next_rostered"] > 0
    )
    df["has_target"] = df["target"].notna() & (df["target_minutes"] >= min_target_minutes)
    df["weight"] = (df["target_minutes"].clip(upper=2500) / 2500).fillna(0.0)
    return df


def build_market_dataset(
    logs: pd.DataFrame,
    salaries: pd.DataFrame,
    seasons: pd.DataFrame,
    params: ShrinkageParams,
    accolades: pd.DataFrame | None = None,
) -> pd.DataFrame:
    bounds = season_bounds(logs)
    caps = dict(zip(seasons.season_id, seasons.salary_cap, strict=True))
    sal = salaries[salaries.quality_flag.isna()]
    rows = []
    for sid in sorted(bounds.index):
        nxt = next_season(sid)
        f = season_features(logs, sid, params).reset_index()
        f = with_accolades(f, accolades, nxt)  # honors before the salary season only
        s = sal[sal.season_id == nxt][["player_id", "amount"]]
        f = f.merge(s, on="player_id", how="left")
        f["target_season"] = nxt
        cap = caps.get(nxt)
        f["cap"] = cap
        f["target"] = f["amount"] / cap if cap else None
        rows.append(f)
    df = pd.concat(rows, ignore_index=True)
    df["has_target"] = df["target"].notna()
    df["weight"] = 1.0
    return df


FEATURES = MODEL_FEATURES


def as_date(x) -> date:
    return pd.Timestamp(x).date()
