"""Load normalized logs from the database into analytical frames, cached as Parquet per data version."""

from __future__ import annotations

import threading
from functools import lru_cache

import pandas as pd
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from valyou.config import get_settings
from valyou.db import models as m
from valyou.features.build import prepare_logs

_lock = threading.Lock()


def current_data_version(session: Session) -> str | None:
    return session.execute(
        select(m.IngestionRun.data_version)
        .where(m.IngestionRun.status == "succeeded")
        .order_by(m.IngestionRun.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def _read(session: Session, sql: str) -> pd.DataFrame:
    return pd.read_sql(text(sql), session.connection())


def load_logs(session: Session, data_version: str | None = None) -> pd.DataFrame:
    data_version = data_version or current_data_version(session) or "none"
    return _load_cached(data_version, session.get_bind().url.render_as_string(hide_password=False))


@lru_cache(maxsize=2)
def _load_cached(data_version: str, db_url: str) -> pd.DataFrame:
    from valyou.db.session import get_sessionmaker

    with _lock:
        settings = get_settings()
        path = settings.processed_dir / f"logs_{data_version}.parquet"
        if path.exists() and data_version != "none":
            return pd.read_parquet(path)
        with get_sessionmaker(db_url)() as session:
            pl = _read(
                session,
                "SELECT game_id, player_id, team_id, game_date, season_id, game_type, status, started, minutes, pts, fgm, fga, fg3m, fg3a, ftm, fta, oreb, dreb, ast, stl, blk, tov, pf, plus_minus FROM player_game_logs",
            )
            tl = _read(
                session, "SELECT game_id, team_id, possessions_est, minutes, pts, opp_pts FROM team_game_logs"
            )
        logs = prepare_logs(pl, tl)
        if data_version != "none":
            settings.processed_dir.mkdir(parents=True, exist_ok=True)
            logs.to_parquet(path, index=False)
        return logs


def load_team_logs(session: Session) -> pd.DataFrame:
    return _read(
        session,
        "SELECT t.game_id, t.team_id, t.opponent_team_id, t.won, t.minutes, t.pts, t.opp_pts, t.possessions_est, g.game_date, g.season_id, g.game_type FROM team_game_logs t JOIN games g ON g.id = t.game_id",
    )


def load_accolades(session: Session) -> pd.DataFrame:
    """All season honors (All-Star, All-League teams, award voting) for market-model features."""
    return _read(
        session,
        "SELECT player_id, season_id, kind, detail, vote_share, won FROM player_accolades",
    )


def load_salaries(session: Session) -> pd.DataFrame:
    """One salary record per player-season. A user-imported record is an explicit correction and
    takes precedence over the bundled source; otherwise the first stored record is used."""
    df = _read(
        session,
        "SELECT id, player_id, season_id, amount, basis, team_label, source_key, quality_flag FROM salary_records",
    )
    return dedupe_salaries(df)


def dedupe_salaries(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    user = df["source_key"].astype(str).str.startswith("user_import")
    order = df.assign(_user=user).sort_values(
        ["_user", "id"] if "id" in df else ["_user"], ascending=[False, True] if "id" in df else [False]
    )
    return order.drop_duplicates(["player_id", "season_id"]).drop(columns=["_user"]).reset_index(drop=True)


def load_impact(session: Session) -> pd.DataFrame:
    return _read(
        session,
        "SELECT player_id, season_id, source, minutes, possessions, offense, defense, total FROM impact_ratings",
    )


def load_seasons(session: Session) -> pd.DataFrame:
    return _read(
        session,
        "SELECT id AS season_id, end_year, salary_cap, regular_season_start, regular_season_end FROM seasons ORDER BY end_year",
    )
