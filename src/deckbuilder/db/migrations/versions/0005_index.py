"""Embeddings e índice lexical das cartas (etapa 5).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _card_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["oracle_id"],
        ["card.oracle_id"],
        name=op.f(f"fk_{table}_oracle_id_card"),
        ondelete="CASCADE",
    )


def upgrade() -> None:
    op.create_table(
        "card_embedding",
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("vector", Vector(768), nullable=False),
        _card_fk("card_embedding"),
        sa.PrimaryKeyConstraint("oracle_id", "kind", name=op.f("pk_card_embedding")),
    )
    op.create_table(
        "card_search",
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("search_tsv", postgresql.TSVECTOR(), nullable=False),
        _card_fk("card_search"),
        sa.PrimaryKeyConstraint("oracle_id", name=op.f("pk_card_search")),
    )
    op.create_index("ix_card_search_tsv", "card_search", ["search_tsv"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_table("card_search")
    op.drop_table("card_embedding")
