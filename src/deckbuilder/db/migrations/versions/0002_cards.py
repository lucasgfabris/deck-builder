"""Cartas, faces, impressões, rulings e tags.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "card",
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("layout", sa.String(length=32), nullable=False),
        sa.Column("type_line", sa.Text(), nullable=False),
        sa.Column("mana_cost", sa.Text(), nullable=False),
        sa.Column("cmc", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("oracle_text_full", sa.Text(), nullable=False),
        sa.Column("color_identity_mask", sa.SmallInteger(), nullable=False),
        sa.Column("colors_mask", sa.SmallInteger(), nullable=False),
        sa.Column("produced_mana_mask", sa.SmallInteger(), nullable=False),
        sa.Column("is_legendary", sa.Boolean(), nullable=False),
        sa.Column("is_creature", sa.Boolean(), nullable=False),
        sa.Column("is_basic", sa.Boolean(), nullable=False),
        sa.Column("is_deck_card", sa.Boolean(), nullable=False),
        sa.Column("can_be_commander", sa.Boolean(), nullable=False),
        sa.Column("partner_kind", sa.String(length=32), nullable=True),
        sa.Column("partner_value", sa.Text(), nullable=True),
        sa.Column("partner_with_oracle_id", sa.UUID(), nullable=True),
        sa.Column("deck_limit", sa.Integer(), nullable=True),
        sa.Column("commander_legality", sa.String(length=16), nullable=False),
        sa.Column("game_changer", sa.Boolean(), nullable=False),
        sa.Column("game_changer_category", sa.String(length=32), nullable=True),
        sa.Column("paper_available", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("edhrec_rank", sa.Integer(), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("raw", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("oracle_id", name=op.f("pk_card")),
    )
    op.create_index("ix_card_name", "card", ["name"], unique=False)
    op.create_index(
        "ix_card_pool",
        "card",
        ["commander_legality", "paper_available", "is_deck_card"],
        unique=False,
    )
    op.create_table(
        "tag",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("aliases", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tag")),
    )
    op.create_table(
        "card_face",
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("face_index", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("mana_cost", sa.Text(), nullable=False),
        sa.Column("type_line", sa.Text(), nullable=False),
        sa.Column("oracle_text", sa.Text(), nullable=False),
        sa.Column("colors_mask", sa.SmallInteger(), nullable=False),
        sa.Column("power", sa.String(length=16), nullable=True),
        sa.Column("toughness", sa.String(length=16), nullable=True),
        sa.Column("loyalty", sa.String(length=16), nullable=True),
        sa.Column("defense", sa.String(length=16), nullable=True),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_card_face_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("oracle_id", "face_index", name=op.f("pk_card_face")),
    )
    op.create_table(
        "card_keyword",
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("keyword", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_card_keyword_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("oracle_id", "keyword", name=op.f("pk_card_keyword")),
    )
    op.create_index("ix_card_keyword_keyword", "card_keyword", ["keyword"], unique=False)
    op.create_table(
        "card_tag",
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("tag_id", sa.UUID(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("weight", sa.String(length=16), nullable=False),
        sa.Column("annotation", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_card_tag_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_id"], ["tag.id"], name=op.f("fk_card_tag_tag_id_tag"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("oracle_id", "tag_id", "source", name=op.f("pk_card_tag")),
    )
    op.create_index("ix_card_tag_tag_id", "card_tag", ["tag_id"], unique=False)
    op.create_table(
        "card_type",
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("face_index", sa.SmallInteger(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_card_type_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "oracle_id", "face_index", "kind", "value", name=op.f("pk_card_type")
        ),
    )
    op.create_index("ix_card_type_value", "card_type", ["kind", "value"], unique=False)
    op.create_table(
        "printing",
        sa.Column("scryfall_id", sa.UUID(), nullable=False),
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("set", sa.String(length=16), nullable=False),
        sa.Column("collector_number", sa.String(length=32), nullable=False),
        sa.Column("lang", sa.String(length=8), nullable=False),
        sa.Column("released_at", sa.Date(), nullable=False),
        sa.Column("games", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("digital", sa.Boolean(), nullable=False),
        sa.Column("prices", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_printing_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("scryfall_id", name=op.f("pk_printing")),
    )
    op.create_index("ix_printing_oracle_id", "printing", ["oracle_id"], unique=False)
    op.create_table(
        "ruling",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("oracle_id", sa.UUID(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("published_at", sa.Date(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["oracle_id"],
            ["card.oracle_id"],
            name=op.f("fk_ruling_oracle_id_card"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ruling")),
    )
    op.create_index("ix_ruling_oracle_id", "ruling", ["oracle_id"], unique=False)
    op.create_table(
        "tag_edge",
        sa.Column("parent_id", sa.UUID(), nullable=False),
        sa.Column("child_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["child_id"], ["tag.id"], name=op.f("fk_tag_edge_child_id_tag"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["tag.id"], name=op.f("fk_tag_edge_parent_id_tag"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("parent_id", "child_id", name=op.f("pk_tag_edge")),
    )
    op.add_column(
        "ingestion_run", sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("ingestion_run", "loaded_at")
    op.drop_table("tag_edge")
    op.drop_index("ix_ruling_oracle_id", table_name="ruling")
    op.drop_table("ruling")
    op.drop_index("ix_printing_oracle_id", table_name="printing")
    op.drop_table("printing")
    op.drop_index("ix_card_type_value", table_name="card_type")
    op.drop_table("card_type")
    op.drop_index("ix_card_tag_tag_id", table_name="card_tag")
    op.drop_table("card_tag")
    op.drop_index("ix_card_keyword_keyword", table_name="card_keyword")
    op.drop_table("card_keyword")
    op.drop_table("card_face")
    op.drop_table("tag")
    op.drop_index("ix_card_pool", table_name="card")
    op.drop_index("ix_card_name", table_name="card")
    op.drop_table("card")
