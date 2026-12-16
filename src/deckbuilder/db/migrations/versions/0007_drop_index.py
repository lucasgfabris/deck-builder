"""Remove os embeddings e o índice lexical (D32): o construtor não usa busca semântica.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_table("card_search")
    op.drop_table("card_embedding")


def downgrade() -> None:
    op.create_table(
        "card_embedding",
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("vector", Vector(768), nullable=False),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_card_embedding_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("oracle_id", "kind", name=op.f("pk_card_embedding")),
    )
    op.create_table(
        "card_search",
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("search_tsv", postgresql.TSVECTOR(), nullable=False),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_card_search_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("oracle_id", name=op.f("pk_card_search")),
    )
    op.create_index("ix_card_search_tsv", "card_search", ["search_tsv"], postgresql_using="gin")
