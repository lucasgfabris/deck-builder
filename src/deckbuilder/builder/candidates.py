"""Cartas que podem entrar no deck, com tudo o que a pontuação precisa, filtradas por R5 e R12."""

import math
import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from deckbuilder.db.models import Card, CardFace, CardKeyword, CardTag, CardType, Tag
from deckbuilder.enrich.extractor import CONSUMES, PROVIDES, ROLE
from deckbuilder.enrich.features import effective_features
from deckbuilder.enrich.service import pool_filter
from deckbuilder.normalize.loader import batched
from deckbuilder.rules.cards import CardInfo
from deckbuilder.synergy.graph import Themes


@dataclass(frozen=True)
class Candidate:
    card: CardInfo
    front_name: str
    layout: str = "normal"
    produced_mana_mask: int = 0
    edhrec_rank: int | None = None
    popularity: float = 0.0
    roles: frozenset[str] = frozenset()
    themes: Themes = field(default_factory=Themes)

    @property
    def oracle_id(self) -> uuid.UUID:
        return self.card.oracle_id

    @property
    def name(self) -> str:
        return self.card.name

    @property
    def is_land(self) -> bool:
        """Pela face da frente: uma mágica com terreno no verso conta como mágica."""
        return "Land" in self.card.types


def popularity(rank: int | None, worst: int) -> float:
    """1 para a carta mais usada no EDHREC, 0 para a sem posição (D18)."""
    if rank is None or worst < 2:
        return 0.0
    return max(0.0, 1.0 - math.log(rank) / math.log(worst))


def load_candidates(session: Session, identity: int | None = None) -> list[Candidate]:
    """Todo o pool dentro da identidade (`None`: qualquer cor), em ordem de nome."""
    where = pool_filter()
    if identity is not None:
        where.append(Card.color_identity_mask.bitwise_and(0b11111 & ~identity) == 0)
    rows = session.execute(
        select(
            Card.oracle_id,
            Card.name,
            Card.layout,
            Card.mana_cost,
            Card.cmc,
            Card.oracle_text_full,
            Card.color_identity_mask,
            Card.produced_mana_mask,
            Card.is_basic,
            Card.can_be_commander,
            Card.partner_kind,
            Card.partner_value,
            Card.partner_with_oracle_id,
            Card.deck_limit,
            Card.game_changer,
            Card.game_changer_category,
            Card.edhrec_rank,
        )
        .where(*where)
        .order_by(Card.name, Card.oracle_id)
    ).all()
    ids = [row.oracle_id for row in rows]
    worst = max((row.edhrec_rank or 0 for row in rows), default=0)

    fronts: dict[uuid.UUID, str] = {}
    types: dict[uuid.UUID, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    keywords: dict[uuid.UUID, set[str]] = defaultdict(set)
    tags: dict[uuid.UUID, set[str]] = defaultdict(set)
    features: dict[uuid.UUID, set[tuple[str, str]]] = {}
    for chunk in batched(ids, 5000):
        for oracle_id, name in session.execute(
            select(CardFace.oracle_id, CardFace.name).where(
                CardFace.oracle_id.in_(chunk), CardFace.face_index == 0
            )
        ):
            fronts[oracle_id] = name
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
        for oracle_id, slug in session.execute(
            select(CardTag.oracle_id, Tag.slug)
            .join(Tag, Tag.id == CardTag.tag_id)
            .where(CardTag.oracle_id.in_(chunk), Tag.type == "oracle")
        ):
            tags[oracle_id].add(slug)
        features.update(effective_features(session, chunk))

    candidates = []
    for row in rows:
        found = features.get(row.oracle_id, set())
        info = CardInfo(
            oracle_id=row.oracle_id,
            name=row.name,
            mana_cost=row.mana_cost,
            cmc=float(row.cmc),
            oracle_text=row.oracle_text_full,
            color_identity_mask=row.color_identity_mask,
            is_basic=row.is_basic,
            can_be_commander=row.can_be_commander,
            partner_kind=row.partner_kind,
            partner_value=row.partner_value,
            partner_with_oracle_id=row.partner_with_oracle_id,
            deck_limit=row.deck_limit,
            game_changer=row.game_changer,
            game_changer_category=row.game_changer_category,
            types=frozenset(types[row.oracle_id]["type"]),
            subtypes=frozenset(types[row.oracle_id]["sub"]),
            keywords=frozenset(keywords[row.oracle_id]),
            tags=frozenset(tags[row.oracle_id]),
        )
        candidates.append(
            Candidate(
                card=info,
                front_name=fronts.get(row.oracle_id, row.name),
                layout=row.layout,
                produced_mana_mask=row.produced_mana_mask,
                edhrec_rank=row.edhrec_rank,
                popularity=popularity(row.edhrec_rank, worst),
                roles=frozenset(name for name, relation in found if relation == ROLE),
                themes=Themes(
                    provides=frozenset(n for n, relation in found if relation == PROVIDES),
                    consumes=frozenset(n for n, relation in found if relation == CONSUMES),
                ),
            )
        )
    return candidates
