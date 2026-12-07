"""player accolades

Revision ID: d41a7c2e9b10
Revises: c9a6baceb6b4
Create Date: 2026-10-01 12:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d41a7c2e9b10"
down_revision: Union[str, Sequence[str], None] = "c9a6baceb6b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "player_accolades",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("player_id", sa.Integer(), nullable=False),
        sa.Column("season_id", sa.String(length=7), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("detail", sa.String(length=24), nullable=False),
        sa.Column("vote_share", sa.Float(), nullable=True),
        sa.Column("won", sa.Boolean(), nullable=False),
        sa.Column("source_key", sa.String(length=64), nullable=False),
        sa.Column("link_method", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["player_id"], ["players.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("player_id", "season_id", "kind", "detail", name="uq_accolade"),
    )
    with op.batch_alter_table("player_accolades", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_player_accolades_player_id"), ["player_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_player_accolades_season_id"), ["season_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("player_accolades", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_player_accolades_season_id"))
        batch_op.drop_index(batch_op.f("ix_player_accolades_player_id"))
    op.drop_table("player_accolades")
