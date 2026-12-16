import gzip
import time
import uuid
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path
from typing import Any

import orjson
from sqlalchemy import bindparam, delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.base import table_of
from deckbuilder.db.models import (
    Card,
    CardFace,
    CardKeyword,
    CardTag,
    CardType,
    Ruling,
    Tag,
    TagEdge,
)
from deckbuilder.normalize.card import normalize_card
from deckbuilder.normalize.scryfall_models import (
    OracleTag,
    PrintingGames,
    ScryfallCard,
    ScryfallRuling,
)

BATCH_SIZE = 2000
TAGGER_SOURCE = "tagger"
TAG_COLUMNS = ("slug", "label", "type", "description", "aliases")


@dataclass(frozen=True)
class LoadSummary:
    cards: int
    paper_cards: int
    rulings: int
    tags: int
    taggings: int
    seconds: float


def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with gzip.open(path, "rb") as fh:
        for line in fh:
            if line.strip():
                yield orjson.loads(line)


def batched[T](items: Iterable[T], size: int = BATCH_SIZE) -> Iterator[list[T]]:
    iterator = iter(items)
    while batch := list(islice(iterator, size)):
        yield batch


def load_all(session_factory: sessionmaker[Session], snapshots: dict[str, Path]) -> LoadSummary:
    """Carrega os quatro datasets do Scryfall numa transação só."""
    started = time.monotonic()
    with session_factory.begin() as session:
        cards = load_oracle_cards(session, snapshots["oracle_cards"])
        known = set(session.scalars(select(Card.oracle_id)))
        paper_cards = mark_paper_available(session, snapshots["default_cards"])
        rulings = load_rulings(session, snapshots["rulings"], known)
        tags, taggings = load_oracle_tags(session, snapshots["oracle_tags"], known)
    return LoadSummary(
        cards=cards,
        paper_cards=paper_cards,
        rulings=rulings,
        tags=tags,
        taggings=taggings,
        seconds=time.monotonic() - started,
    )


def load_oracle_cards(session: Session, path: Path) -> int:
    loaded_at = datetime.now(UTC)
    for table in (CardFace, CardKeyword, CardType):
        session.execute(delete(table))

    upsert = insert(table_of(Card))
    upsert = upsert.on_conflict_do_update(
        index_elements=[Card.oracle_id],
        set_={
            column.name: upsert.excluded[column.name]
            for column in table_of(Card).columns
            if column.name != "oracle_id"
        },
    )
    count = 0
    for batch in batched(iter_jsonl(path)):
        records = [
            normalize_card(ScryfallCard.model_validate(raw), raw, loaded_at) for raw in batch
        ]
        session.execute(upsert, [record.card for record in records])
        session.execute(
            insert(table_of(CardFace)), [face for record in records for face in record.faces]
        )
        keywords = [
            {"oracle_id": record.card["oracle_id"], "keyword": keyword}
            for record in records
            for keyword in record.keywords
        ]
        if keywords:
            session.execute(insert(table_of(CardKeyword)), keywords)
        session.execute(
            insert(table_of(CardType)), [row for record in records for row in record.types]
        )
        count += len(records)

    session.execute(delete(Card).where(Card.loaded_at < loaded_at))
    _resolve_partner_with(session)
    return count


def _resolve_partner_with(session: Session) -> None:
    session.execute(
        text(
            """
            UPDATE card AS c
            SET partner_with_oracle_id = t.oracle_id
            FROM card AS t
            WHERE c.partner_kind = 'partner_with'
              AND t.name = c.partner_value
              AND t.commander_legality <> 'not_legal'
            """
        )
    )


def mark_paper_available(session: Session, path: Path) -> int:
    """R5: lê todas as impressões do `default_cards` só para saber quais cartas existem em
    papel. Nada das impressões é gravado."""
    paper: set[uuid.UUID] = set()
    for raw in iter_jsonl(path):
        printing = PrintingGames.model_validate(raw)
        if "paper" in printing.games:
            paper.add(printing.resolved_oracle_id)
    session.execute(
        text("UPDATE card SET paper_available = (oracle_id = ANY(:ids))").bindparams(
            bindparam("ids", value=list(paper))
        )
    )
    return session.scalar(text("SELECT count(*) FROM card WHERE paper_available")) or 0


def load_rulings(session: Session, path: Path, known: set[uuid.UUID]) -> int:
    session.execute(delete(Ruling))
    count = 0
    for batch in batched(iter_jsonl(path)):
        rows = [
            ruling.model_dump()
            for ruling in (ScryfallRuling.model_validate(raw) for raw in batch)
            if ruling.oracle_id in known
        ]
        if rows:
            session.execute(insert(table_of(Ruling)), rows)
        count += len(rows)
    return count


def load_oracle_tags(session: Session, path: Path, known: set[uuid.UUID]) -> tuple[int, int]:
    """D11: tags pelo `id`, hierarquia em `tag_edge`, marcações com `source = tagger`."""
    tags = [OracleTag.model_validate(raw) for raw in iter_jsonl(path)]
    tag_ids = {tag.id for tag in tags}

    upsert = insert(table_of(Tag))
    upsert = upsert.on_conflict_do_update(
        index_elements=[Tag.id],
        set_={name: upsert.excluded[name] for name in TAG_COLUMNS},
    )
    for tag_batch in batched(tags):
        session.execute(
            upsert,
            [
                {
                    "id": tag.id,
                    "slug": tag.slug,
                    "label": tag.label,
                    "type": tag.type,
                    "description": tag.description,
                    "aliases": tag.aliases or [],
                }
                for tag in tag_batch
            ],
        )
    session.execute(delete(Tag).where(Tag.id.not_in(tag_ids)))

    session.execute(delete(TagEdge))
    edges = {
        (parent, tag.id) for tag in tags for parent in tag.parent_ids or () if parent in tag_ids
    } | {(tag.id, child) for tag in tags for child in tag.child_ids or () if child in tag_ids}
    for edge_batch in batched(sorted(edges)):
        session.execute(
            insert(table_of(TagEdge)),
            [{"parent_id": parent, "child_id": child} for parent, child in edge_batch],
        )

    session.execute(delete(CardTag).where(CardTag.source == TAGGER_SOURCE))
    taggings: dict[tuple[uuid.UUID, uuid.UUID], dict[str, Any]] = {}
    for tag in tags:
        for tagging in tag.taggings:
            if tagging.oracle_id in known:
                taggings[(tagging.oracle_id, tag.id)] = {
                    "oracle_id": tagging.oracle_id,
                    "tag_id": tag.id,
                    "source": TAGGER_SOURCE,
                    "weight": tagging.weight,
                    "annotation": tagging.annotation,
                }
    for tagging_batch in batched(taggings.values()):
        session.execute(insert(table_of(CardTag)), tagging_batch)
    return len(tags), len(taggings)
