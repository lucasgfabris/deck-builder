"""Tabelas de controle da ingestão.

Revision ID: 0001
Revises: 0000
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = "0000"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ingestion_run",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("dataset", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("path", sa.Text(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_ingestion_run"),
    )
    op.create_index(
        "ix_ingestion_run_lookup",
        "ingestion_run",
        ["source", "dataset", "status", "updated_at"],
    )
    op.create_table(
        "scryfall_migration",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("performed_at", sa.Date(), nullable=False),
        sa.Column("strategy", sa.String(16), nullable=False),
        sa.Column("old_scryfall_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("new_scryfall_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_scryfall_migration"),
    )


def downgrade() -> None:
    op.drop_table("scryfall_migration")
    op.drop_index("ix_ingestion_run_lookup", table_name="ingestion_run")
    op.drop_table("ingestion_run")
