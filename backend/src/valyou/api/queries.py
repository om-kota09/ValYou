"""Read-side queries over stored snapshots (league tables, history, coverage)."""

from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pandas as pd
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from valyou.db import models as m
from valyou.features.store import current_data_version
from valyou.ingest.normalize import name_key
from valyou.ingest.offseason import TEAM_WIKI_NAMES
from valyou.modeling.registry import champion

TEAM_NAMES = set(TEAM_WIKI_NAMES.values())


def serving_versions(session: Session) -> tuple[m.ModelRun | None, str | None]:
    return champion(session, "contribution"), current_data_version(session)


def snapshot_dates(session: Session, season_id: str | None = None) -> pd.DataFrame:
    run, dv = serving_versions(session)
    if run is None:
        return pd.DataFrame(columns=["season_id", "as_of"])
    q = select(m.ValuationPool.season_id, m.ValuationPool.as_of).where(
        m.ValuationPool.model_run_id == run.id, m.ValuationPool.data_version == dv
    )
    if season_id:
        q = q.where(m.ValuationPool.season_id == season_id)
    return pd.DataFrame(
        session.execute(q.order_by(m.ValuationPool.as_of)).all(), columns=["season_id", "as_of"]
    )


def pick_snapshot(session: Session, season_id: str, as_of: date | None) -> date | None:
    d = snapshot_dates(session, season_id)
    if d.empty:
        return None
    if as_of is None:
        return d.as_of.max()
    le = d[d.as_of <= as_of]
    return le.as_of.max() if not le.empty else None


def league_table(session: Session, season_id: str, snap: date) -> pd.DataFrame:
    run, dv = serving_versions(session)
    sql = text(
        """
        SELECT v.player_id, p.name, p.name_key, CASE WHEN p.is_synthetic THEN 1 ELSE 0 END AS is_synthetic, v.team_id, ts.tricode AS team, v.games, v.minutes,
               v.contribution, v.contribution_lo, v.contribution_hi, v.expected_minutes, v.expected_availability,
               v.value, v.value_lo, v.value_hi, v.market_estimate, v.market_lo, v.market_hi, v.salary,
               s.quality_flag AS salary_quality_flag, ph.thumb_url AS photo_url
        FROM valuation_snapshots v
        JOIN players p ON p.id = v.player_id
        LEFT JOIN player_photos ph ON ph.player_id = v.player_id
        LEFT JOIN team_seasons ts ON ts.team_id = v.team_id AND ts.season_id = v.season_id
        LEFT JOIN salary_records s ON s.player_id = v.player_id AND s.season_id = v.season_id
        WHERE v.as_of = :d AND v.model_run_id = :r AND v.data_version = :dv
        """
    )
    df = pd.read_sql(sql, session.connection(), params={"d": snap, "r": run.id, "dv": dv})
    df = df.drop_duplicates("player_id")
    df["is_synthetic"] = df["is_synthetic"].astype(bool)
    df["surplus"] = df["value"] - df["salary"]
    df["value_vs_market"] = df["value"] - df["market_estimate"]
    df["value_width"] = df["value_hi"] - df["value_lo"]
    df["role"] = pd.cut(
        df["expected_minutes"], [-1, 12, 24, 30, 99], labels=["fringe", "bench", "rotation", "starter"]
    ).astype(str)
    df["mpg"] = df["minutes"] / df["games"].where(df["games"] > 0)
    return df


def filter_sort(
    df: pd.DataFrame,
    *,
    q: str | None,
    team: str | None,
    role: str | None,
    min_games: int,
    has_salary: bool | None,
    sort: str,
    order: str,
) -> pd.DataFrame:
    if q:
        k = name_key(q)
        df = df[df.name_key.str.contains(k, regex=False)]
    if team:
        df = df[df.team == team.upper()]
    if role:
        df = df[df.role == role]
    if min_games:
        df = df[df.games >= min_games]
    if has_salary is True:
        df = df[df.salary.notna()]
    sort_col = {
        "value": "value",
        "salary": "salary",
        "surplus": "surplus",
        "minutes": "minutes",
        "uncertainty": "value_width",
        "contribution": "contribution",
        "market": "market_estimate",
        "value_vs_market": "value_vs_market",
        "name": "name",
        "games": "games",
    }.get(sort, "value")
    return df.sort_values(sort_col, ascending=(order == "asc"), na_position="last")


OFFSEASON_KINDS = ("trade", "signing", "two_way", "draft_signing", "waived", "abroad")


def offseason(session: Session, season_id: str | None, team: str | None, kind: str | None) -> dict:
    """Moves for an upcoming season, each with the player's value from the season just played."""
    seasons = [r[0] for r in session.execute(select(m.Transaction.season_id).distinct()).all()]
    if not seasons:
        return {"season": None, "seasons": [], "previous_season": None, "items": [], "teams": []}
    season_id = season_id if season_id in seasons else max(seasons)
    prev = f"{int(season_id[:4]) - 1}-{season_id[2:4]}"
    q = select(m.Transaction).where(m.Transaction.season_id == season_id)
    if kind:
        q = q.where(m.Transaction.kind == kind)
    tx = pd.DataFrame(
        [
            {
                "player_id": t.player_id,
                "player_name": t.player_name,
                "kind": t.kind,
                "date": t.happened_on,
                "from_team": t.from_team,
                "to_team": t.to_team,
                "detail": t.detail,
                "source_url": t.source_url,
            }
            for t in session.execute(q).scalars()
        ]
    )
    if tx.empty:
        return {
            "season": season_id,
            "seasons": sorted(seasons),
            "previous_season": prev,
            "items": [],
            "teams": [],
        }
    if team:
        tx = tx[(tx.to_team == team) | (tx.from_team == team)]
    snap = pick_snapshot(session, prev, None)
    vals = (
        league_table(session, prev, snap)[["player_id", "value", "market_estimate", "salary", "photo_url"]]
        if snap
        else None
    )
    nxt = pd.read_sql(
        text(
            "SELECT player_id, amount AS next_salary, option AS next_option FROM future_salaries WHERE season_id = :s"
        ),
        session.connection(),
        params={"s": season_id},
    ).drop_duplicates("player_id")
    photos = pd.read_sql(text("SELECT player_id, thumb_url FROM player_photos"), session.connection())
    out = tx.merge(nxt, on="player_id", how="left").merge(photos, on="player_id", how="left")
    if vals is not None:
        out = out.merge(
            vals.drop(columns=["photo_url"]).rename(
                columns={"value": "prev_value", "market_estimate": "prev_market", "salary": "prev_salary"}
            ),
            on="player_id",
            how="left",
        )
    else:
        out["prev_value"] = out["prev_market"] = out["prev_salary"] = np.nan
    out["next_surplus"] = out["prev_value"] - out["next_salary"]
    out = out.sort_values(["date", "player_name"], ascending=[False, True], na_position="last")
    # Net estimated value each team brought in minus sent out (players with a valuation only).
    moved = out.dropna(subset=["prev_value"])
    gains = moved.groupby("to_team").prev_value.sum()
    losses = moved.dropna(subset=["from_team"]).groupby("from_team").prev_value.sum()
    teams = sorted(set(out.to_team.dropna()) | set(out.from_team.dropna()))
    team_rows = [
        {
            "team": t,
            "value_in": float(gains.get(t, 0.0)),
            "value_out": float(losses.get(t, 0.0)),
            "net_value": float(gains.get(t, 0.0) - losses.get(t, 0.0)),
        }
        for t in teams
        if t in TEAM_NAMES
    ]
    return {
        "season": season_id,
        "seasons": sorted(seasons),
        "previous_season": prev,
        "value_as_of": snap,
        "items": out.rename(columns={"thumb_url": "photo_url"}).replace({np.nan: None}).to_dict("records"),
        "teams": sorted(team_rows, key=lambda r: -r["net_value"]),
        "source": "Wikipedia, List of {} NBA season transactions (CC BY-SA 4.0)".format(
            season_id.replace("-", "\u2013")
        ),
    }


def freshness(session: Session) -> dict:
    """When each source was last retrieved, and how far the newest data reaches."""
    rows = session.execute(
        select(m.SourceSnapshot.source_key, func.max(m.SourceSnapshot.retrieved_at)).group_by(
            m.SourceSnapshot.source_key
        )
    ).all()
    from valyou.ingest.sources import SOURCES

    return {
        "sources": [
            {"source": k, "title": SOURCES[k].title if k in SOURCES else k, "retrieved_at": t}
            for k, t in sorted(rows, key=lambda r: r[1] or datetime.min, reverse=True)
        ],
        "latest_game_date": session.execute(select(func.max(m.Game.game_date))).scalar_one_or_none(),
        "latest_move_date": session.execute(select(func.max(m.Transaction.happened_on))).scalar_one_or_none(),
        "upcoming_season": session.execute(select(func.max(m.Transaction.season_id))).scalar_one_or_none(),
    }


def upcoming_for_player(session: Session, player_id: int) -> dict | None:
    """The player's listed team, age and contracted salary for the upcoming season, if known."""
    r = (
        session.execute(
            select(m.RosterEntry)
            .where(m.RosterEntry.player_id == player_id)
            .order_by(m.RosterEntry.season_id.desc())
        )
        .scalars()
        .first()
    )
    fs = (
        session.execute(
            select(m.FutureSalary)
            .where(m.FutureSalary.player_id == player_id)
            .order_by(m.FutureSalary.season_id)
        )
        .scalars()
        .all()
    )
    if r is None and not fs:
        return None
    team = session.get(m.Team, r.team_id) if r else None
    age = None
    if r and r.birth_date:
        start = date(int(r.season_id[:4]), 10, 1)
        age = (
            start.year
            - r.birth_date.year
            - ((start.month, start.day) < (r.birth_date.month, r.birth_date.day))
        )
    return {
        "season": r.season_id if r else (fs[0].season_id if fs else None),
        "team": team.tricode if team else None,
        "team_name": f"{team.city} {team.name}" if team else None,
        "position": r.position if r else None,
        "birth_date": r.birth_date if r else None,
        "age_at_season_start": age,
        "contracted": [{"season": f.season_id, "amount": f.amount, "option": f.option} for f in fs],
        "roster_source": r.source_url if r else None,
    }


def player_history(session: Session, player_id: int) -> pd.DataFrame:
    run, dv = serving_versions(session)
    if run is None:
        return pd.DataFrame()
    sql = text(
        """
        SELECT v.season_id, v.as_of, v.games, v.minutes, v.contribution, v.contribution_lo, v.contribution_hi,
               v.value, v.value_lo, v.value_hi, v.market_estimate, v.salary, v.team_id, ts.tricode AS team
        FROM valuation_snapshots v
        LEFT JOIN team_seasons ts ON ts.team_id = v.team_id AND ts.season_id = v.season_id
        WHERE v.player_id = :p AND v.model_run_id = :r AND v.data_version = :dv ORDER BY v.as_of
        """
    )
    return pd.read_sql(sql, session.connection(), params={"p": player_id, "r": run.id, "dv": dv})


def coverage(session: Session) -> list[dict]:
    rows = session.execute(
        text(
            """
            SELECT s.id, s.salary_cap, s.regular_season_start, s.regular_season_end,
              (SELECT COUNT(*) FROM games g WHERE g.season_id = s.id AND g.game_type='regular') AS games,
              (SELECT COUNT(DISTINCT player_id) FROM player_game_logs l WHERE l.season_id = s.id AND l.status='played') AS players,
              (SELECT COUNT(*) FROM salary_records r WHERE r.season_id = s.id) AS salary_records,
              (SELECT COUNT(*) FROM salary_records r WHERE r.season_id = s.id AND r.quality_flag IS NOT NULL) AS salary_flagged,
              (SELECT COUNT(*) FROM impact_ratings i WHERE i.season_id = s.id) AS impact_ratings
            FROM seasons s ORDER BY s.end_year
            """
        )
    ).all()
    return [
        {
            "season": r[0],
            "salary_cap": r[1],
            "start": r[2],
            "end": r[3],
            "regular_games": r[4],
            "players": r[5],
            "salary_records": r[6],
            "salary_flagged": r[7],
            "impact_ratings": r[8],
        }
        for r in rows
    ]


def issue_counts(session: Session) -> list[dict]:
    last = session.execute(
        select(func.max(m.IngestionRun.id)).where(m.IngestionRun.status == "succeeded")
    ).scalar_one_or_none()
    if last is None:
        return []
    rows = session.execute(
        select(
            m.ValidationIssue.source_key, m.ValidationIssue.severity, m.ValidationIssue.reason, func.count()
        )
        .where(m.ValidationIssue.run_id == last)
        .group_by(m.ValidationIssue.source_key, m.ValidationIssue.severity, m.ValidationIssue.reason)
    ).all()
    return [{"source": r[0], "severity": r[1], "reason": r[2], "count": r[3]} for r in rows]
