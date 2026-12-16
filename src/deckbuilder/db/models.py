import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from deckbuilder.db.base import Base


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


class IngestionRun(Base):
    __tablename__ = "ingestion_run"
    __table_args__ = (
        Index("ix_ingestion_run_lookup", "source", "dataset", "status", "updated_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    dataset: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sha256: Mapped[str | None] = mapped_column(String(64))
    path: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    loaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Card(Base):
    __tablename__ = "card"
    __table_args__ = (
        Index("ix_card_name", "name"),
        Index("ix_card_pool", "commander_legality", "paper_available", "is_deck_card"),
    )

    oracle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    layout: Mapped[str] = mapped_column(String(32))
    type_line: Mapped[str] = mapped_column(Text)
    mana_cost: Mapped[str] = mapped_column(Text)
    cmc: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    oracle_text_full: Mapped[str] = mapped_column(Text)
    color_identity_mask: Mapped[int] = mapped_column(SmallInteger)
    colors_mask: Mapped[int] = mapped_column(SmallInteger)
    produced_mana_mask: Mapped[int] = mapped_column(SmallInteger)
    is_legendary: Mapped[bool] = mapped_column(Boolean)
    is_creature: Mapped[bool] = mapped_column(Boolean)
    is_basic: Mapped[bool] = mapped_column(Boolean)
    is_deck_card: Mapped[bool] = mapped_column(Boolean)
    can_be_commander: Mapped[bool] = mapped_column(Boolean)
    partner_kind: Mapped[str | None] = mapped_column(String(32))
    partner_value: Mapped[str | None] = mapped_column(Text)
    partner_with_oracle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    deck_limit: Mapped[int | None] = mapped_column(Integer)
    commander_legality: Mapped[str] = mapped_column(String(16))
    game_changer: Mapped[bool] = mapped_column(Boolean)
    game_changer_category: Mapped[str | None] = mapped_column(String(32))
    paper_available: Mapped[bool] = mapped_column(Boolean, server_default="false")
    edhrec_rank: Mapped[int | None] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CardFace(Base):
    __tablename__ = "card_face"

    oracle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("card.oracle_id", ondelete="CASCADE"), primary_key=True
    )
    face_index: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    mana_cost: Mapped[str] = mapped_column(Text)
    type_line: Mapped[str] = mapped_column(Text)
    oracle_text: Mapped[str] = mapped_column(Text)
    colors_mask: Mapped[int] = mapped_column(SmallInteger)
    power: Mapped[str | None] = mapped_column(String(16))
    toughness: Mapped[str | None] = mapped_column(String(16))
    loyalty: Mapped[str | None] = mapped_column(String(16))
    defense: Mapped[str | None] = mapped_column(String(16))


class CardKeyword(Base):
    __tablename__ = "card_keyword"
    __table_args__ = (Index("ix_card_keyword_keyword", "keyword"),)

    oracle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("card.oracle_id", ondelete="CASCADE"), primary_key=True
    )
    keyword: Mapped[str] = mapped_column(Text, primary_key=True)


class CardType(Base):
    __tablename__ = "card_type"
    __table_args__ = (Index("ix_card_type_value", "kind", "value"),)

    oracle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("card.oracle_id", ondelete="CASCADE"), primary_key=True
    )
    face_index: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    value: Mapped[str] = mapped_column(Text, primary_key=True)


class Ruling(Base):
    __tablename__ = "ruling"
    __table_args__ = (Index("ix_ruling_oracle_id", "oracle_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    oracle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("card.oracle_id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(16))
    published_at: Mapped[date] = mapped_column(Date)
    comment: Mapped[str] = mapped_column(Text)


class Tag(Base):
    __tablename__ = "tag"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    slug: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(String(16))
    description: Mapped[str | None] = mapped_column(Text)
    aliases: Mapped[list[str]] = mapped_column(ARRAY(Text))


class TagEdge(Base):
    __tablename__ = "tag_edge"

    parent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tag.id", ondelete="CASCADE"), primary_key=True
    )
    child_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tag.id", ondelete="CASCADE"), primary_key=True
    )


class CardTag(Base):
    __tablename__ = "card_tag"
    __table_args__ = (Index("ix_card_tag_tag_id", "tag_id"),)

    oracle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("card.oracle_id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tag.id", ondelete="CASCADE"), primary_key=True
    )
    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    weight: Mapped[str] = mapped_column(String(16))
    annotation: Mapped[str | None] = mapped_column(Text)


class CardFeature(Base):
    """Função (`relation = role`) ou tema (`provides`/`consumes`) de uma carta, por origem."""

    __tablename__ = "card_feature"
    __table_args__ = (Index("ix_card_feature_feature", "feature", "relation"),)

    oracle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("card.oracle_id", ondelete="CASCADE"), primary_key=True
    )
    feature: Mapped[str] = mapped_column(Text, primary_key=True)
    relation: Mapped[str] = mapped_column(String(16), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    strength: Mapped[int] = mapped_column(SmallInteger)
    evidence: Mapped[str | None] = mapped_column(Text)


EMBEDDING_DIM = 768


class CardEmbedding(Base):
    """Vetor de um documento da carta (D7). `content_hash` é do modelo e do texto do documento."""

    __tablename__ = "card_embedding"

    oracle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("card.oracle_id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    model: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    vector: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))


class CardSearch(Base):
    """Índice lexical da carta (D9)."""

    __tablename__ = "card_search"
    __table_args__ = (Index("ix_card_search_tsv", "search_tsv", postgresql_using="gin"),)

    oracle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("card.oracle_id", ondelete="CASCADE"), primary_key=True
    )
    search_tsv: Mapped[str] = mapped_column(TSVECTOR)


class Combo(Base):
    """Combo do Commander Spellbook que só usa cartas nomeadas (D14)."""

    __tablename__ = "combo"
    __table_args__ = (Index("ix_combo_card_count", "card_count"),)

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    card_count: Mapped[int] = mapped_column(SmallInteger)
    produces: Mapped[list[str]] = mapped_column(ARRAY(Text))
    popularity: Mapped[int | None] = mapped_column(Integer)


class ComboCard(Base):
    __tablename__ = "combo_card"
    __table_args__ = (Index("ix_combo_card_oracle_id", "oracle_id"),)

    combo_id: Mapped[str] = mapped_column(
        ForeignKey("combo.id", ondelete="CASCADE"), primary_key=True
    )
    oracle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("card.oracle_id", ondelete="CASCADE"), primary_key=True
    )
    quantity: Mapped[int] = mapped_column(SmallInteger)
