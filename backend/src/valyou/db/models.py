"""Relational schema.

Conventions:
- Provider identifiers are stored next to internal keys with uniqueness constraints so
  re-running ingestion upserts instead of duplicating.
- Missing observations stay NULL. A player-game row with status "dnp_coach" has NULL
  minutes/stats, which is different from a played game with zero points.
- Every derived row references the source snapshot or model run it came from.
"""

from __future__ import annotations

import math
from datetime import date, datetime

import numpy as np
from sqlalchemy import JSON as _JSON
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator


def json_safe(v):
    """Strict-JSON form of a value: NaN/inf become null and numpy scalars become Python types.

    PostgreSQL's json type rejects NaN, and SQLite silently stores it, so everything written to a
    JSON column goes through here to behave the same on both."""
    if isinstance(v, dict):
        return {str(k): json_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [json_safe(x) for x in v]
    if isinstance(v, np.ndarray):
        return [json_safe(x) for x in v.tolist()]
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v


class JSON(TypeDecorator):
    impl = _JSON
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else json_safe(value)


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.utcnow()


class SourceSnapshot(Base):
    """One retrieved file from one provider. Immutable once written."""

    __tablename__ = "source_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(64), index=True)
    url: Mapped[str] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime)
    sha256: Mapped[str] = mapped_column(String(64))
    bytes: Mapped[int] = mapped_column(Integer)
    row_count: Mapped[int | None] = mapped_column(Integer)
    coverage_start: Mapped[date | None] = mapped_column(Date)
    coverage_end: Mapped[date | None] = mapped_column(Date)
    license_note: Mapped[str] = mapped_column(Text, default="")
    __table_args__ = (UniqueConstraint("source_key", "url", "sha256", name="uq_snapshot_content"),)


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running|succeeded|failed
    data_version: Mapped[str | None] = mapped_column(String(32))
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class ValidationIssue(Base):
    """Quarantined rows: kept with a reason instead of being dropped silently."""

    __tablename__ = "validation_issues"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("ingestion_runs.id"), index=True)
    source_key: Mapped[str] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(String(16))  # quarantined|warning
    reason: Mapped[str] = mapped_column(String(128), index=True)
    row_ref: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)


class Season(Base):
    __tablename__ = "seasons"
    id: Mapped[str] = mapped_column(String(7), primary_key=True)  # "2019-20"
    end_year: Mapped[int] = mapped_column(Integer, unique=True)
    salary_cap: Mapped[float | None] = mapped_column(Float)
    cap_source: Mapped[str] = mapped_column(Text, default="")
    regular_season_start: Mapped[date | None] = mapped_column(Date)
    regular_season_end: Mapped[date | None] = mapped_column(Date)


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(primary_key=True)  # NBA team id (stable across relocations/renames)
    tricode: Mapped[str] = mapped_column(String(3))  # most recent tricode
    city: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(64))


class TeamSeason(Base):
    __tablename__ = "team_seasons"
    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    season_id: Mapped[str] = mapped_column(ForeignKey("seasons.id"))
    tricode: Mapped[str] = mapped_column(String(3))
    city: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("team_id", "season_id"),)


class Player(Base):
    __tablename__ = "players"
    id: Mapped[int] = mapped_column(primary_key=True)
    nba_person_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(128), index=True)
    name_key: Mapped[str] = mapped_column(String(128), index=True)  # accent/punctuation-folded
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    first_season: Mapped[str | None] = mapped_column(String(7))
    last_season: Mapped[str | None] = mapped_column(String(7))
    position: Mapped[str | None] = mapped_column(String(8))


class PlayerIdentityLink(Base):
    """Maps an external provider key (e.g. Basketball-Reference id, salary-row name) to a player."""

    __tablename__ = "player_identity_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    provider_key: Mapped[str] = mapped_column(String(128))
    method: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("provider", "provider_key", name="uq_identity_provider_key"),)


class Game(Base):
    __tablename__ = "games"
    id: Mapped[int] = mapped_column(primary_key=True)  # NBA game id
    season_id: Mapped[str] = mapped_column(ForeignKey("seasons.id"), index=True)
    game_date: Mapped[date] = mapped_column(Date, index=True)
    game_type: Mapped[str] = mapped_column(String(16))  # regular|playoff
    home_team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    away_team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    status: Mapped[str] = mapped_column(String(16), default="final")
    source_snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("source_snapshots.id"))


class TeamGameLog(Base):
    __tablename__ = "team_game_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), index=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    opponent_team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    is_home: Mapped[bool | None] = mapped_column(Boolean)
    won: Mapped[bool | None] = mapped_column(Boolean)
    minutes: Mapped[float | None] = mapped_column(Float)
    pts: Mapped[int | None] = mapped_column(Integer)
    opp_pts: Mapped[int | None] = mapped_column(Integer)
    fga: Mapped[int | None] = mapped_column(Integer)
    fta: Mapped[int | None] = mapped_column(Integer)
    oreb: Mapped[int | None] = mapped_column(Integer)
    dreb: Mapped[int | None] = mapped_column(Integer)
    tov: Mapped[int | None] = mapped_column(Integer)
    possessions_est: Mapped[float | None] = mapped_column(Float)
    __table_args__ = (UniqueConstraint("game_id", "team_id", name="uq_team_game"),)


class PlayerGameLog(Base):
    """One player on one team's box score for one game.

    status: played | dnp_coach | out_injury_illness | out_rest | out_personal |
            out_suspension | out_other. Absence of a row means the player was not
            on that team's box score (not on roster or provider omitted the row).
    """

    __tablename__ = "player_game_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), index=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    game_date: Mapped[date] = mapped_column(Date, index=True)
    season_id: Mapped[str] = mapped_column(String(7), index=True)
    game_type: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(24))
    started: Mapped[bool | None] = mapped_column(Boolean)
    minutes: Mapped[float | None] = mapped_column(Float)
    pts: Mapped[int | None] = mapped_column(Integer)
    fgm: Mapped[int | None] = mapped_column(Integer)
    fga: Mapped[int | None] = mapped_column(Integer)
    fg3m: Mapped[int | None] = mapped_column(Integer)
    fg3a: Mapped[int | None] = mapped_column(Integer)
    ftm: Mapped[int | None] = mapped_column(Integer)
    fta: Mapped[int | None] = mapped_column(Integer)
    oreb: Mapped[int | None] = mapped_column(Integer)
    dreb: Mapped[int | None] = mapped_column(Integer)
    ast: Mapped[int | None] = mapped_column(Integer)
    stl: Mapped[int | None] = mapped_column(Integer)
    blk: Mapped[int | None] = mapped_column(Integer)
    tov: Mapped[int | None] = mapped_column(Integer)
    pf: Mapped[int | None] = mapped_column(Integer)
    plus_minus: Mapped[float | None] = mapped_column(Float)
    source_snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("source_snapshots.id"))
    __table_args__ = (
        UniqueConstraint("game_id", "player_id", name="uq_player_game"),
        Index("ix_pgl_player_date", "player_id", "game_date"),
    )


class ImpactRating(Base):
    """External season-level impact estimate (FiveThirtyEight RAPTOR). Used as a training target."""

    __tablename__ = "impact_ratings"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    season_id: Mapped[str] = mapped_column(ForeignKey("seasons.id"))
    source: Mapped[str] = mapped_column(String(32))  # raptor_modern|raptor_historical
    minutes: Mapped[float | None] = mapped_column(Float)
    possessions: Mapped[float | None] = mapped_column(Float)
    offense: Mapped[float | None] = mapped_column(Float)
    defense: Mapped[float | None] = mapped_column(Float)
    total: Mapped[float | None] = mapped_column(Float)
    war_reg_season: Mapped[float | None] = mapped_column(Float)
    source_snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("source_snapshots.id"))
    __table_args__ = (UniqueConstraint("player_id", "season_id", "source", name="uq_impact"),)


class SalaryRecord(Base):
    """Observed annual compensation for one player-season as reported by a source.

    basis documents what the number is. The bundled historical source reports a single
    annual salary figure per player-season and does not distinguish cash salary from cap hit;
    that is recorded as basis="reported_annual_salary".
    """

    __tablename__ = "salary_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    season_id: Mapped[str] = mapped_column(ForeignKey("seasons.id"), index=True)
    amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    basis: Mapped[str] = mapped_column(String(32))  # reported_annual_salary|cap_hit|cash_salary
    team_label: Mapped[str | None] = mapped_column(String(64))
    source_key: Mapped[str] = mapped_column(String(64))
    source_player_name: Mapped[str | None] = mapped_column(String(128))
    link_method: Mapped[str | None] = mapped_column(String(64))
    # e.g. "repeated_prior_season": same amount as the prior season, a known copy-error pattern
    # in the bundled source. Kept visible, excluded from market-model training.
    quality_flag: Mapped[str | None] = mapped_column(String(48))
    source_snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("source_snapshots.id"))
    __table_args__ = (UniqueConstraint("player_id", "season_id", "source_key", "basis", name="uq_salary"),)


class PlayerAccolade(Base):
    """A season honor: All-Star selection, All-NBA/All-Defensive/All-Rookie team, or award voting.

    season_id has no foreign key on purpose: honors from before the box-score coverage still
    count toward a player's career totals. Used only as market (salary) model inputs.
    """

    __tablename__ = "player_accolades"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    season_id: Mapped[str] = mapped_column(String(7), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # all_star|all_nba|all_defense|all_rookie|award
    detail: Mapped[str] = mapped_column(String(24))  # team (1st|2nd|3rd), award (mvp|dpoy|...) or "selected"
    vote_share: Mapped[float | None] = mapped_column(Float)
    won: Mapped[bool] = mapped_column(Boolean, default=True)
    source_key: Mapped[str] = mapped_column(String(64))
    link_method: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("player_id", "season_id", "kind", "detail", name="uq_accolade"),)


class Transaction(Base):
    """A roster move (trade, signing, waiver, draft signing, departure abroad) from a season's
    transaction list. player_id is null for players with no NBA box-score row yet (for example
    unsigned draftees). season_id is the season the move prepares for, with no foreign key
    because an upcoming season has no games yet."""

    __tablename__ = "transactions"
    id: Mapped[int] = mapped_column(primary_key=True)
    season_id: Mapped[str] = mapped_column(String(7), index=True)
    happened_on: Mapped[date | None] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(24))  # trade|signing|two_way|waived|abroad|draft_signing
    player_name: Mapped[str] = mapped_column(String(128))
    player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), index=True)
    from_team: Mapped[str | None] = mapped_column(String(64))
    to_team: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(String(256))
    link_method: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        UniqueConstraint("season_id", "kind", "player_name", "happened_on", "to_team", name="uq_transaction"),
    )


class RosterEntry(Base):
    """A player listed on a team's roster page for a season (upcoming seasons included)."""

    __tablename__ = "roster_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    season_id: Mapped[str] = mapped_column(String(7), index=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    player_name: Mapped[str] = mapped_column(String(128))
    player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), index=True)
    position: Mapped[str | None] = mapped_column(String(16))
    birth_date: Mapped[date | None] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(String(256))
    __table_args__ = (UniqueConstraint("season_id", "team_id", "player_name", name="uq_roster_entry"),)


class PlayerPhoto(Base):
    """A freely licensed photo from Wikimedia Commons, matched through Wikidata's NBA.com id.
    Shown with its author and license, as the license requires."""

    __tablename__ = "player_photos"
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), primary_key=True)
    thumb_url: Mapped[str] = mapped_column(String(512))
    file_page: Mapped[str] = mapped_column(String(512))
    artist: Mapped[str | None] = mapped_column(String(256))
    license: Mapped[str | None] = mapped_column(String(64))
    license_url: Mapped[str | None] = mapped_column(String(256))


class FutureSalary(Base):
    """Contracted salary for a season that has not started (from end-of-season contract tables)."""

    __tablename__ = "future_salaries"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    season_id: Mapped[str] = mapped_column(String(7))
    amount: Mapped[float] = mapped_column(Float)
    option: Mapped[str | None] = mapped_column(String(32))  # player_option|team_option|...
    source_key: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("player_id", "season_id", "source_key", name="uq_future_salary"),)


class Contract(Base):
    """Contract-level terms (signing date, years, guarantees). No permitted source is bundled yet;
    the table exists so an import adapter can populate it without schema changes."""

    __tablename__ = "contracts"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    signed_on: Mapped[date | None] = mapped_column(Date)
    contract_type: Mapped[str | None] = mapped_column(
        String(32)
    )  # rookie_scale|minimum|max|extension|rfa|ufa|other
    first_season_id: Mapped[str | None] = mapped_column(String(7))
    years: Mapped[int | None] = mapped_column(Integer)
    total_value: Mapped[float | None] = mapped_column(Float)
    guaranteed_value: Mapped[float | None] = mapped_column(Float)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    source_key: Mapped[str] = mapped_column(String(64))


class ModelRun(Base):
    __tablename__ = "model_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)  # contribution|market
    algorithm: Mapped[str] = mapped_column(String(32))
    version: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(16))  # trained|failed|implemented_not_validated
    data_version: Mapped[str] = mapped_column(String(32))
    feature_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    artifact_path: Mapped[str | None] = mapped_column(Text)
    artifact_sha256: Mapped[str | None] = mapped_column(String(64))
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    card: Mapped[dict] = mapped_column(JSON, default=dict)


class ModelPromotion(Base):
    """Append-only promotion log. The champion for a kind is the latest row; rollback appends."""

    __tablename__ = "model_promotions"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    model_run_id: Mapped[int] = mapped_column(ForeignKey("model_runs.id"))
    previous_model_run_id: Mapped[int | None] = mapped_column(ForeignKey("model_runs.id"))
    promoted_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    reason: Mapped[str] = mapped_column(Text, default="")


class ValuationSnapshot(Base):
    """Point-in-time valuation computed in batch for the history chart and league tables.

    Immutable: a new model or data version writes new rows rather than rewriting old ones.
    """

    __tablename__ = "valuation_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    season_id: Mapped[str] = mapped_column(String(7), index=True)
    as_of: Mapped[date] = mapped_column(Date, index=True)
    model_run_id: Mapped[int] = mapped_column(ForeignKey("model_runs.id"), index=True)
    data_version: Mapped[str] = mapped_column(String(32))
    team_id: Mapped[int | None] = mapped_column(Integer)
    games: Mapped[int] = mapped_column(Integer)
    minutes: Mapped[float] = mapped_column(Float)
    contribution: Mapped[float | None] = mapped_column(Float)
    contribution_lo: Mapped[float | None] = mapped_column(Float)
    contribution_hi: Mapped[float | None] = mapped_column(Float)
    expected_minutes: Mapped[float | None] = mapped_column(Float)
    expected_availability: Mapped[float | None] = mapped_column(Float)
    value: Mapped[float | None] = mapped_column(Float)
    value_lo: Mapped[float | None] = mapped_column(Float)
    value_hi: Mapped[float | None] = mapped_column(Float)
    market_estimate: Mapped[float | None] = mapped_column(Float)
    market_lo: Mapped[float | None] = mapped_column(Float)
    market_hi: Mapped[float | None] = mapped_column(Float)
    salary: Mapped[float | None] = mapped_column(Float)
    __table_args__ = (
        UniqueConstraint("player_id", "as_of", "model_run_id", "data_version", name="uq_valuation_snapshot"),
    )


class Job(Base):
    """Durable job record. The worker process claims queued rows; cancellation is cooperative."""

    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)  # simulation|ingest|train|snapshots
    status: Mapped[str] = mapped_column(String(16), index=True, default="queued")
    # queued|running|succeeded|failed|cancelled
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=1)
    owner: Mapped[str | None] = mapped_column(String(64))
    worker_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class ValuationPool(Base):
    """League reference pool used by the dollar mapping at one snapshot date.

    Stored so that any single-player valuation reuses the same denominator; UI filters never
    change it.
    """

    __tablename__ = "valuation_pools"
    id: Mapped[int] = mapped_column(primary_key=True)
    season_id: Mapped[str] = mapped_column(String(7), index=True)
    as_of: Mapped[date] = mapped_column(Date, index=True)
    model_run_id: Mapped[int] = mapped_column(ForeignKey("model_runs.id"))
    data_version: Mapped[str] = mapped_column(String(32))
    pool_size: Mapped[int] = mapped_column(Integer)
    total_positive_par: Mapped[float] = mapped_column(Float)
    budget: Mapped[float] = mapped_column(Float)
    budget_basis: Mapped[str] = mapped_column(String(48))
    baseline_salary: Mapped[float] = mapped_column(Float)
    replacement_level: Mapped[float] = mapped_column(Float)
    pace: Mapped[float] = mapped_column(Float)
    team_games: Mapped[int] = mapped_column(Integer)
    assumptions: Mapped[dict] = mapped_column(JSON, default=dict)
    __table_args__ = (
        UniqueConstraint("season_id", "as_of", "model_run_id", "data_version", name="uq_valuation_pool"),
    )


# --- NFL ---------------------------------------------------------------------------------------
# Separate tables: the NFL build reads nflverse and OverTheCap files and never touches NBA rows.


class NflPlayer(Base):
    __tablename__ = "nfl_players"
    gsis_id: Mapped[str] = mapped_column(String(16), primary_key=True)  # NFL Game Statistics id
    name: Mapped[str] = mapped_column(String(128), index=True)
    position: Mapped[str | None] = mapped_column(String(8))
    position_group: Mapped[str | None] = mapped_column(String(8))
    birth_date: Mapped[date | None] = mapped_column(Date)
    draft_year: Mapped[int | None] = mapped_column(Integer)
    draft_round: Mapped[int | None] = mapped_column(Integer)
    draft_pick: Mapped[int | None] = mapped_column(Integer)
    latest_team: Mapped[str | None] = mapped_column(String(8))
    contract: Mapped[dict | None] = mapped_column(JSON)  # latest OverTheCap contract summary


class NflPlayerSeason(Base):
    """Regular-season totals for one player and season, with snaps and the OverTheCap cap number."""

    __tablename__ = "nfl_player_seasons"
    __table_args__ = (UniqueConstraint("gsis_id", "season", name="uq_nfl_player_season"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    gsis_id: Mapped[str] = mapped_column(ForeignKey("nfl_players.gsis_id"), index=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    team: Mapped[str | None] = mapped_column(String(8))
    position: Mapped[str | None] = mapped_column(String(8))
    games: Mapped[int] = mapped_column(Integer, default=0)
    plays: Mapped[float] = mapped_column(Float, default=0.0)  # credited plays (valued positions)
    epa: Mapped[float | None] = mapped_column(Float)  # EPA on those plays
    offense_snaps: Mapped[float | None] = mapped_column(Float)
    defense_snaps: Mapped[float | None] = mapped_column(Float)
    st_snaps: Mapped[float | None] = mapped_column(Float)
    offense_share: Mapped[float | None] = mapped_column(Float)  # of the team's offensive snaps
    defense_share: Mapped[float | None] = mapped_column(Float)
    cap_number: Mapped[float | None] = mapped_column(Float)  # dollars
    stats: Mapped[dict] = mapped_column(JSON, default=dict)


class NflValuation(Base):
    __tablename__ = "nfl_valuations"
    __table_args__ = (UniqueConstraint("build_id", "gsis_id", "season", name="uq_nfl_valuation"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("nfl_builds.id"), index=True)
    gsis_id: Mapped[str] = mapped_column(ForeignKey("nfl_players.gsis_id"), index=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    position: Mapped[str | None] = mapped_column(String(8))
    in_pool: Mapped[bool] = mapped_column(Boolean, default=False)  # valued by EPA this season
    epa_per_play: Mapped[float | None] = mapped_column(Float)
    shrunk_epa_per_play: Mapped[float | None] = mapped_column(Float)
    par: Mapped[float | None] = mapped_column(Float)  # points above replacement, season pace
    par_lo: Mapped[float | None] = mapped_column(Float)
    par_hi: Mapped[float | None] = mapped_column(Float)
    value: Mapped[float | None] = mapped_column(Float)
    value_lo: Mapped[float | None] = mapped_column(Float)
    value_hi: Mapped[float | None] = mapped_column(Float)
    market_estimate: Mapped[float | None] = mapped_column(Float)
    market_lo: Mapped[float | None] = mapped_column(Float)
    market_hi: Mapped[float | None] = mapped_column(Float)


class NflBuild(Base):
    """One NFL build: data version, fitted rules and model evaluation. The latest row is served."""

    __tablename__ = "nfl_builds"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    data_version: Mapped[str] = mapped_column(String(32))
    latest_season: Mapped[int] = mapped_column(Integer)
    latest_week: Mapped[int | None] = mapped_column(Integer)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)


class MlbPlayer(Base):
    __tablename__ = "mlb_players"
    retro_id: Mapped[str] = mapped_column(String(16), primary_key=True)  # Retrosheet id
    mlbam_id: Mapped[int | None] = mapped_column(Integer)
    bbref_id: Mapped[str | None] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(128), index=True)
    position: Mapped[str | None] = mapped_column(String(4))  # latest main fielding position
    role: Mapped[str | None] = mapped_column(String(4))  # latest pitching role, SP or RP
    birth_date: Mapped[date | None] = mapped_column(Date)
    debut_season: Mapped[int | None] = mapped_column(Integer)
    latest_team: Mapped[str | None] = mapped_column(String(8))


class MlbPlayerSeason(Base):
    """Regular-season totals for one player and season, with run value and reported salary."""

    __tablename__ = "mlb_player_seasons"
    __table_args__ = (UniqueConstraint("retro_id", "season", name="uq_mlb_player_season"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    retro_id: Mapped[str] = mapped_column(ForeignKey("mlb_players.retro_id"), index=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    team: Mapped[str | None] = mapped_column(String(8))  # the team he played most games for
    teams: Mapped[list] = mapped_column(JSON, default=list)
    position: Mapped[str | None] = mapped_column(String(4))
    role: Mapped[str | None] = mapped_column(String(4))
    games: Mapped[int] = mapped_column(Integer, default=0)
    pa: Mapped[float] = mapped_column(Float, default=0.0)  # plate appearances credited
    bf: Mapped[float] = mapped_column(Float, default=0.0)  # batters faced credited
    runs_bat: Mapped[float] = mapped_column(Float, default=0.0)  # RE24 as a hitter
    runs_pit: Mapped[float] = mapped_column(Float, default=0.0)  # RE24 prevented as a pitcher
    salary: Mapped[float | None] = mapped_column(Float)  # dollars
    games_by_position: Mapped[dict] = mapped_column(JSON, default=dict)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)


class MlbValuation(Base):
    """Value for one job (a fielding position or a pitching role) in one season."""

    __tablename__ = "mlb_valuations"
    __table_args__ = (
        UniqueConstraint("build_id", "retro_id", "season", "valued_as", name="uq_mlb_valuation"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("mlb_builds.id"), index=True)
    retro_id: Mapped[str] = mapped_column(ForeignKey("mlb_players.retro_id"), index=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    valued_as: Mapped[str] = mapped_column(String(4))
    opportunities: Mapped[float] = mapped_column(Float)
    runs_per_pa: Mapped[float | None] = mapped_column(Float)
    shrunk_runs_per_pa: Mapped[float | None] = mapped_column(Float)
    rar: Mapped[float | None] = mapped_column(Float)  # runs above replacement
    rar_lo: Mapped[float | None] = mapped_column(Float)
    rar_hi: Mapped[float | None] = mapped_column(Float)
    value: Mapped[float | None] = mapped_column(Float)
    value_lo: Mapped[float | None] = mapped_column(Float)
    value_hi: Mapped[float | None] = mapped_column(Float)


class MlbMarket(Base):
    """Market estimate of a player's pay for one season."""

    __tablename__ = "mlb_market"
    __table_args__ = (UniqueConstraint("build_id", "retro_id", "season", name="uq_mlb_market"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("mlb_builds.id"), index=True)
    retro_id: Mapped[str] = mapped_column(ForeignKey("mlb_players.retro_id"), index=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    market_group: Mapped[str | None] = mapped_column(String(4))
    market_estimate: Mapped[float | None] = mapped_column(Float)
    market_lo: Mapped[float | None] = mapped_column(Float)
    market_hi: Mapped[float | None] = mapped_column(Float)


class MlbBuild(Base):
    """One MLB build: data version, fitted rules and model evaluation. The latest row is served."""

    __tablename__ = "mlb_builds"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    data_version: Mapped[str] = mapped_column(String(32))
    latest_season: Mapped[int] = mapped_column(Integer)
    last_salary_season: Mapped[int | None] = mapped_column(Integer)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
