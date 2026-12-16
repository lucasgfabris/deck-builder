"""Combos do Commander Spellbook (etapa 6).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "combo",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("card_count", sa.SmallInteger(), nullable=False),
        sa.Column("produces", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("popularity", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_combo")),
    )
    op.create_index("ix_combo_card_count", "combo", ["card_count"])
    op.create_table(
        "combo_card",
        sa.Column("combo_id", sa.Text(), nullable=False),
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("quantity", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["combo_id"],
            ["combo.id"],
            name=op.f("fk_combo_card_combo_id_combo"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_combo_card_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("combo_id", "oracle_id", name=op.f("pk_combo_card")),
    )
    op.create_index("ix_combo_card_oracle_id", "combo_card", ["oracle_id"])


def downgrade() -> None:
    op.drop_table("combo_card")
    op.drop_table("combo")
