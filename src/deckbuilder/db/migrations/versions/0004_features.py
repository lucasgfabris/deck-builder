"""Funções e temas das cartas (etapa 4).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "card_feature",
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("feature", sa.Text(), nullable=False),
        sa.Column("relation", sa.String(length=16), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("strength", sa.SmallInteger(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_card_feature_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "oracle_id", "feature", "relation", "source", name=op.f("pk_card_feature")
        ),
    )
    op.create_index(
        "ix_card_feature_feature", "card_feature", ["feature", "relation"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_card_feature_feature", table_name="card_feature")
    op.drop_table("card_feature")
