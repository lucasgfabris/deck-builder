import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from deckbuilder.db.models import Card, CardFace, CardKeyword, CardTag, CardType, Tag


@dataclass(frozen=True)
class CardInfo:
    """O que o validador precisa de uma carta. Tipos e subtipos são os da face da frente."""

    oracle_id: uuid.UUID
    name: str
    mana_cost: str = ""
    cmc: float = 0.0
    oracle_text: str = ""
    color_identity_mask: int = 0
    is_basic: bool = False
    is_deck_card: bool = True
    can_be_commander: bool = False
    partner_kind: str | None = None
    partner_value: str | None = None
    partner_with_oracle_id: uuid.UUID | None = None
    deck_limit: int | None = None
    commander_legality: str = "legal"
    paper_available: bool = True
    game_changer: bool = False
    game_changer_category: str | None = None
    types: frozenset[str] = field(default_factory=frozenset)
    subtypes: frozenset[str] = field(default_factory=frozenset)
    keywords: frozenset[str] = field(default_factory=frozenset)
    tags: frozenset[str] = field(default_factory=frozenset)


def resolve_names(session: Session, names: Iterable[str]) -> dict[str, uuid.UUID]:
    """Nome exato (sem diferenciar maiúsculas) ou nome da face da frente → `oracle_id`.
    Com mais de uma carta no mesmo nome, prefere carta de deck, legal e mais popular."""
    names = list(names)
    wanted = {name.lower() for name in names}
    if not wanted:
        return {}
    front = (
        select(CardFace.oracle_id, func.lower(CardFace.name).label("key"))
        .where(CardFace.face_index == 0)
        .subquery()
    )
    full = select(Card.oracle_id, func.lower(Card.name).label("key")).subquery()
    keys = select(full.c.oracle_id, full.c.key).union(select(front.c.oracle_id, front.c.key))
    candidates = keys.subquery()
    rows = session.execute(
        select(candidates.c.key, Card.oracle_id)
        .join(Card, Card.oracle_id == candidates.c.oracle_id)
        .where(candidates.c.key.in_(list(wanted)))
        .order_by(
            candidates.c.key,
            Card.is_deck_card.desc(),
            case((Card.commander_legality == "legal", 0), else_=1),
            Card.edhrec_rank.asc().nulls_last(),
            Card.name,
        )
    ).all()
    by_key: dict[str, uuid.UUID] = {}
    for key, oracle_id in rows:
        by_key.setdefault(key, oracle_id)
    return {name: by_key[name.lower()] for name in names if name.lower() in by_key}


def load_cards(session: Session, oracle_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, CardInfo]:
    ids = list(set(oracle_ids))
    if not ids:
        return {}
    types: dict[uuid.UUID, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for oracle_id, kind, value in session.execute(
        select(CardType.oracle_id, CardType.kind, CardType.value).where(
            CardType.oracle_id.in_(ids), CardType.face_index == 0
        )
    ):
        types[oracle_id][kind].add(value)
    keywords: dict[uuid.UUID, set[str]] = defaultdict(set)
    for oracle_id, keyword in session.execute(
        select(CardKeyword.oracle_id, CardKeyword.keyword).where(CardKeyword.oracle_id.in_(ids))
    ):
        keywords[oracle_id].add(keyword)
    tags: dict[uuid.UUID, set[str]] = defaultdict(set)
    for oracle_id, slug in session.execute(
        select(CardTag.oracle_id, Tag.slug)
        .join(Tag, Tag.id == CardTag.tag_id)
        .where(CardTag.oracle_id.in_(ids), Tag.type == "oracle")
    ):
        tags[oracle_id].add(slug)

    cards: dict[uuid.UUID, CardInfo] = {}
    for card in session.scalars(select(Card).where(Card.oracle_id.in_(ids))):
        cards[card.oracle_id] = CardInfo(
            oracle_id=card.oracle_id,
            name=card.name,
            mana_cost=card.mana_cost,
            cmc=float(card.cmc),
            oracle_text=card.oracle_text_full,
            color_identity_mask=card.color_identity_mask,
            is_basic=card.is_basic,
            is_deck_card=card.is_deck_card,
            can_be_commander=card.can_be_commander,
            partner_kind=card.partner_kind,
            partner_value=card.partner_value,
            partner_with_oracle_id=card.partner_with_oracle_id,
            deck_limit=card.deck_limit,
            commander_legality=card.commander_legality,
            paper_available=card.paper_available,
            game_changer=card.game_changer,
            game_changer_category=card.game_changer_category,
            types=frozenset(types[card.oracle_id]["type"]),
            subtypes=frozenset(types[card.oracle_id]["sub"]),
            keywords=frozenset(keywords[card.oracle_id]),
            tags=frozenset(tags[card.oracle_id]),
        )
    return cards
