import hashlib
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import ColumnElement, delete, func, insert, select
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.base import table_of
from deckbuilder.db.models import (
    Card,
    CardFace,
    CardFeature,
    CardKeyword,
    CardTag,
    CardType,
    EnrichRun,
    Tag,
    TagEdge,
)
from deckbuilder.enrich.extractor import CardView, TagIndex, Tribes, extract
from deckbuilder.enrich.ontology import Ontology, Strength
from deckbuilder.enrich.text import canonical_text
from deckbuilder.normalize.loader import batched


@dataclass(frozen=True)
class ExtractSummary:
    cards: int
    features: int
    seconds: float


def pool_filter() -> list[ColumnElement[bool]]:
    """R5: o que pode entrar num deck."""
    return [
        Card.commander_legality == "legal",
        Card.paper_available.is_(True),
        Card.is_deck_card.is_(True),
    ]


def load_tag_index(session: Session) -> TagIndex:
    edges = session.execute(select(TagEdge.parent_id, TagEdge.child_id)).all()
    slugs = {tag_id: slug for tag_id, slug in session.execute(select(Tag.id, Tag.slug))}
    return TagIndex.build([(parent, child) for parent, child in edges], slugs)


def load_tribes(session: Session, ontology: Ontology) -> Tribes:
    rows = session.execute(
        select(CardType.value)
        .join(Card, Card.oracle_id == CardType.oracle_id)
        .where(
            CardType.kind == "sub",
            CardType.face_index == 0,
            Card.is_creature.is_(True),
            *pool_filter(),
        )
        .group_by(CardType.value)
        .having(func.count() >= ontology.tribal.min_cards)
    ).scalars()
    return Tribes.build(sorted(rows), ontology.tribal.plurals)


def load_views(session: Session, oracle_ids: list[uuid.UUID] | None = None) -> list[CardView]:
    """Cartas do pool (R5), ou as pedidas, prontas para o extrator."""
    where = [Card.oracle_id.in_(oracle_ids)] if oracle_ids is not None else pool_filter()
    cards = session.execute(
        select(Card.oracle_id, Card.name, Card.is_legendary, Card.oracle_text_full).where(*where)
    ).all()
    ids = [row.oracle_id for row in cards]
    faces: dict[uuid.UUID, list[str]] = defaultdict(list)
    types: dict[uuid.UUID, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    keywords: dict[uuid.UUID, set[str]] = defaultdict(set)
    tags: dict[uuid.UUID, dict[uuid.UUID, Strength]] = defaultdict(dict)
    power: dict[uuid.UUID, str | None] = {}
    for chunk in batched(ids, 5000):
        for oracle_id, name, face_index, face_power in session.execute(
            select(CardFace.oracle_id, CardFace.name, CardFace.face_index, CardFace.power)
            .where(CardFace.oracle_id.in_(chunk))
            .order_by(CardFace.oracle_id, CardFace.face_index)
        ):
            faces[oracle_id].append(name)
            if face_index == 0:
                power[oracle_id] = face_power
        for oracle_id, kind, value in session.execute(
            select(CardType.oracle_id, CardType.kind, CardType.value).where(
                CardType.oracle_id.in_(chunk), CardType.face_index == 0
            )
        ):
            types[oracle_id][kind].add(value)
        for oracle_id, keyword in session.execute(
            select(CardKeyword.oracle_id, CardKeyword.keyword).where(
                CardKeyword.oracle_id.in_(chunk)
            )
        ):
            keywords[oracle_id].add(keyword)
        for oracle_id, tag_id, weight in session.execute(
            select(CardTag.oracle_id, CardTag.tag_id, CardTag.weight).where(
                CardTag.oracle_id.in_(chunk)
            )
        ):
            tags[oracle_id][tag_id] = Strength.of(weight)
    return [
        CardView(
            oracle_id=row.oracle_id,
            name=row.name,
            text=canonical_text(
                row.oracle_text_full, row.name, faces[row.oracle_id], legendary=row.is_legendary
            ),
            types=frozenset(types[row.oracle_id]["type"]),
            subtypes=frozenset(types[row.oracle_id]["sub"]),
            supertypes=frozenset(types[row.oracle_id]["super"]),
            keywords=frozenset(keywords[row.oracle_id]),
            tags=tags[row.oracle_id],
            power=power.get(row.oracle_id),
        )
        for row in cards
    ]


def run_extraction(
    session_factory: sessionmaker[Session], ontology: Ontology, fingerprint: str = ""
) -> ExtractSummary:
    """Refaz `card_feature` de regras e tags para todo o pool. É rápido, e mudança na ontologia
    vale para todas as cartas, então não compensa filtrar por `content_hash` (R6) aqui."""
    started = time.monotonic()
    with session_factory.begin() as session:
        views = load_views(session)
        index = load_tag_index(session)
        tribes = load_tribes(session, ontology)
        rows = [
            {
                "oracle_id": view.oracle_id,
                "feature": feature.feature,
                "relation": feature.relation,
                "source": feature.source,
                "strength": int(feature.strength),
                "evidence": feature.evidence,
            }
            for view in views
            for feature in extract(view, ontology, index, tribes)
        ]
        session.execute(delete(CardFeature))
        for chunk in batched(rows):
            session.execute(insert(table_of(CardFeature)), chunk)
        session.add(EnrichRun(fingerprint=fingerprint, cards=len(views), features=len(rows)))
    return ExtractSummary(len(views), len(rows), time.monotonic() - started)


def untranslated_tribes(session: Session, ontology: Ontology) -> list[str]:
    """Tribos do pool sem nome em português na ontologia (só valem pelo nome em inglês)."""
    tribes = set(load_tribes(session, ontology).names.values())
    return sorted(tribes - set(ontology.tribal.aliases))


ENRICH_SOURCE = Path(__file__).resolve().parent


def ontology_fingerprint(ontology_dir: Path, source_dir: Path = ENRICH_SOURCE) -> str:
    """Hash da ontologia e do código do extrator: se mudar, as features precisam ser refeitas."""
    digest = hashlib.sha256()
    files = sorted(ontology_dir.glob("*.yaml")) + sorted(source_dir.glob("*.py"))
    for path in files:
        digest.update(path.name.encode())
        # Sem diferença entre CRLF e LF: o Git no Windows pode trocar as quebras de linha.
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def enrich_is_current(session: Session, fingerprint: str) -> bool:
    last = session.scalar(select(EnrichRun.fingerprint).order_by(EnrichRun.id.desc()).limit(1))
    return last == fingerprint


def ensure_enriched(
    session_factory: sessionmaker[Session],
    ontology: Ontology,
    ontology_dir: Path,
    force: bool = False,
) -> ExtractSummary | None:
    """Refaz as features se as cartas mudaram (`force`) ou se a ontologia ou o extrator mudaram
    desde o último `enrich`. Devolve None quando não precisou."""
    fingerprint = ontology_fingerprint(ontology_dir)
    if not force:
        with session_factory() as session:
            if enrich_is_current(session, fingerprint):
                return None
    return run_extraction(session_factory, ontology, fingerprint)
