"""Remove impressões e migrações do Scryfall: o projeto só usa a carta.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_table("scryfall_migration")
    op.drop_index(op.f("ix_printing_oracle_id"), table_name="printing")
    op.drop_table("printing")
    op.execute("DELETE FROM ingestion_run WHERE source = 'scryfall' AND dataset = 'migrations'")


def downgrade() -> None:
    op.create_table(
        "printing",
        sa.Column("scryfall_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("oracle_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("set", sa.VARCHAR(length=16), autoincrement=False, nullable=False),
        sa.Column("collector_number", sa.VARCHAR(length=32), autoincrement=False, nullable=False),
        sa.Column("lang", sa.VARCHAR(length=8), autoincrement=False, nullable=False),
        sa.Column("released_at", sa.DATE(), autoincrement=False, nullable=False),
        sa.Column("games", postgresql.ARRAY(sa.TEXT()), autoincrement=False, nullable=False),
        sa.Column("digital", sa.BOOLEAN(), autoincrement=False, nullable=False),
        sa.Column(
            "prices", postgresql.JSONB(astext_type=sa.Text()), autoincrement=False, nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_printing_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("scryfall_id", name=op.f("pk_printing")),
    )
    op.create_index(op.f("ix_printing_oracle_id"), "printing", ["oracle_id"], unique=False)
    op.create_table(
        "scryfall_migration",
        sa.Column("id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("performed_at", sa.DATE(), autoincrement=False, nullable=False),
        sa.Column("strategy", sa.VARCHAR(length=16), autoincrement=False, nullable=False),
        sa.Column("old_scryfall_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("new_scryfall_id", sa.UUID(), autoincrement=False, nullable=True),
        sa.Column("note", sa.TEXT(), autoincrement=False, nullable=True),
        sa.Column(
            "fetched_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column(
            "applied_at", postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=True
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scryfall_migration")),
    )
