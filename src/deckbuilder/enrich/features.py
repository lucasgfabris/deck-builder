"""Funções e temas que valem para o construtor, juntando as origens (D11)."""

import uuid
from collections import defaultdict
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from deckbuilder.db.models import CardFeature
from deckbuilder.enrich.ontology import Strength

Feature = tuple[str, str]  # (feature, relation)


def effective_features(
    session: Session, oracle_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, set[Feature]]:
    """União das origens (regras e tags), só com peso `median` ou mais (R22)."""
    ids = list(oracle_ids)
    result: dict[uuid.UUID, set[Feature]] = defaultdict(set)
    for oracle_id, feature, relation in session.execute(
        select(CardFeature.oracle_id, CardFeature.feature, CardFeature.relation).where(
            CardFeature.oracle_id.in_(ids), CardFeature.strength >= int(Strength.MEDIAN)
        )
    ):
        result[oracle_id].add((feature, relation))
    return {oracle_id: result.get(oracle_id, set()) for oracle_id in ids}
