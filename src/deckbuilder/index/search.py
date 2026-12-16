"""D9: busca híbrida (lexical e vetorial) com Reciprocal Rank Fusion, dentro dos filtros SQL.

A busca vetorial é exata (sem índice aproximado): com 33 mil cartas ela responde em
milissegundos, e o resultado é sempre o mesmo (R19)."""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from deckbuilder.db.models import Card, CardEmbedding, CardSearch, CardType
from deckbuilder.enrich.service import pool_filter
from deckbuilder.index.document import CANONICAL, FUNCTIONAL
from deckbuilder.index.embedder import Embedder

RRF_K = 60
DEPTH = 200
_WORD = re.compile(r"[a-z0-9+/']{2,}")


@dataclass(frozen=True)
class SearchFilters:
    """R5 vale sempre; o resto é opcional."""

    identity_mask: int | None = None
    types: frozenset[str] = field(default_factory=frozenset)
    max_cmc: float | None = None
    commanders_only: bool = False


@dataclass(frozen=True)
class Hit:
    oracle_id: uuid.UUID
    score: float


def _filtered(statement: Select[Any], filters: SearchFilters) -> Select[Any]:
    statement = statement.where(*pool_filter())
    if filters.identity_mask is not None:
        outside = 0b11111 & ~filters.identity_mask
        statement = statement.where(Card.color_identity_mask.bitwise_and(outside) == 0)
    if filters.types:
        statement = statement.where(
            Card.oracle_id.in_(
                select(CardType.oracle_id).where(
                    CardType.kind == "type",
                    CardType.face_index == 0,
                    CardType.value.in_(filters.types),
                )
            )
        )
    if filters.max_cmc is not None:
        statement = statement.where(Card.cmc <= filters.max_cmc)
    if filters.commanders_only:
        statement = statement.where(Card.can_be_commander.is_(True))
    return statement


def fuse(rankings: Sequence[Sequence[uuid.UUID]], k: int = RRF_K) -> list[Hit]:
    """Reciprocal Rank Fusion; empate decidido pelo id, para o resultado não variar."""
    scores: dict[uuid.UUID, float] = {}
    for ranking in rankings:
        for position, oracle_id in enumerate(ranking, start=1):
            scores[oracle_id] = scores.get(oracle_id, 0.0) + 1.0 / (k + position)
    ordered = sorted(scores.items(), key=lambda item: (-item[1], str(item[0])))
    return [Hit(oracle_id, score) for oracle_id, score in ordered]


class CardIndex:
    def __init__(self, session: Session, embedder: Embedder | None) -> None:
        self.session = session
        self.embedder = embedder

    def lexical(self, query: str, filters: SearchFilters, depth: int = DEPTH) -> list[uuid.UUID]:
        words = _WORD.findall(query.lower())
        if not words:
            return []
        tsquery = func.websearch_to_tsquery("english", " or ".join(words))
        statement = (
            select(CardSearch.oracle_id)
            .join(Card, Card.oracle_id == CardSearch.oracle_id)
            .where(CardSearch.search_tsv.op("@@")(tsquery))
            .order_by(
                func.ts_rank_cd(CardSearch.search_tsv, tsquery, 1).desc(),
                Card.edhrec_rank.asc().nulls_last(),
                CardSearch.oracle_id,
            )
            .limit(depth)
        )
        return list(self.session.scalars(_filtered(statement, filters)))

    def vector(
        self, vector: list[float], kind: str, filters: SearchFilters, depth: int = DEPTH
    ) -> list[uuid.UUID]:
        statement = (
            select(CardEmbedding.oracle_id)
            .join(Card, Card.oracle_id == CardEmbedding.oracle_id)
            .where(CardEmbedding.kind == kind)
            .order_by(CardEmbedding.vector.cosine_distance(vector), CardEmbedding.oracle_id)
            .limit(depth)
        )
        return list(self.session.scalars(_filtered(statement, filters)))

    def search(self, query: str, filters: SearchFilters | None = None, k: int = 20) -> list[Hit]:
        filters = filters or SearchFilters()
        rankings = [self.lexical(query, filters)]
        if self.embedder:
            vector = self.embedder.embed_query(query)
            rankings += [self.vector(vector, kind, filters) for kind in (CANONICAL, FUNCTIONAL)]
        return fuse(rankings)[:k]
