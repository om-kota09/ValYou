"""off-season transactions, rosters, player photos and future salaries

Revision ID: e7b3f0a91c42
Revises: d41a7c2e9b10
Create Date: 2026-10-02 12:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e7b3f0a91c42"
down_revision: Union[str, Sequence[str], None] = "d41a7c2e9b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("season_id", sa.String(length=7), nullable=False),
        sa.Column("happened_on", sa.Date(), nullable=True),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("player_name", sa.String(length=128), nullable=False),
        sa.Column("player_id", sa.Integer(), nullable=True),
        sa.Column("from_team", sa.String(length=64), nullable=True),
        sa.Column("to_team", sa.String(length=64), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("source_url", sa.String(length=256), nullable=False),
        sa.Column("link_method", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["player_id"], ["players.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("season_id", "kind", "player_name", "happened_on", "to_team", name="uq_transaction"),
    )
    with op.batch_alter_table("transactions", schema=None) as b:
        b.create_index(b.f("ix_transactions_season_id"), ["season_id"], unique=False)
        b.create_index(b.f("ix_transactions_player_id"), ["player_id"], unique=False)

    op.create_table(
        "roster_entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("season_id", sa.String(length=7), nullable=False),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.Column("player_name", sa.String(length=128), nullable=False),
        sa.Column("player_id", sa.Integer(), nullable=True),
        sa.Column("position", sa.String(length=16), nullable=True),
        sa.Column("birth_date", sa.Date(), nullable=True),
        sa.Column("source_url", sa.String(length=256), nullable=False),
        sa.ForeignKeyConstraint(["player_id"], ["players.id"]),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("season_id", "team_id", "player_name", name="uq_roster_entry"),
    )
    with op.batch_alter_table("roster_entries", schema=None) as b:
        b.create_index(b.f("ix_roster_entries_season_id"), ["season_id"], unique=False)
        b.create_index(b.f("ix_roster_entries_team_id"), ["team_id"], unique=False)
        b.create_index(b.f("ix_roster_entries_player_id"), ["player_id"], unique=False)

    op.create_table(
        "player_photos",
        sa.Column("player_id", sa.Integer(), nullable=False),
        sa.Column("thumb_url", sa.String(length=512), nullable=False),
        sa.Column("file_page", sa.String(length=512), nullable=False),
        sa.Column("artist", sa.String(length=256), nullable=True),
        sa.Column("license", sa.String(length=64), nullable=True),
        sa.Column("license_url", sa.String(length=256), nullable=True),
        sa.ForeignKeyConstraint(["player_id"], ["players.id"]),
        sa.PrimaryKeyConstraint("player_id"),
    )

    op.create_table(
        "future_salaries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("player_id", sa.Integer(), nullable=False),
        sa.Column("season_id", sa.String(length=7), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("option", sa.String(length=32), nullable=True),
        sa.Column("source_key", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["player_id"], ["players.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("player_id", "season_id", "source_key", name="uq_future_salary"),
    )
    with op.batch_alter_table("future_salaries", schema=None) as b:
        b.create_index(b.f("ix_future_salaries_player_id"), ["player_id"], unique=False)


def downgrade() -> None:
    op.drop_table("future_salaries")
    op.drop_table("player_photos")
    op.drop_table("roster_entries")
    op.drop_table("transactions")
