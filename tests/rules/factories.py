import uuid
from typing import Any

from deckbuilder.rules.cards import CardInfo
from deckbuilder.rules.violations import Deck

W, U, B, R, G = 1, 2, 4, 8, 16


def card(name: str, *types: str, **fields: Any) -> CardInfo:
    """Carta de teste: legal, em papel, incolor, do tipo pedido (padrão Artifact)."""
    fields.setdefault("types", frozenset(types or ("Artifact",)))
    for key in ("subtypes", "keywords", "tags"):
        if key in fields:
            fields[key] = frozenset(fields[key])
    return CardInfo(oracle_id=uuid.uuid4(), name=name, **fields)


def commander(name: str = "Leader", identity: int = W | B | R, **fields: Any) -> CardInfo:
    return card(
        name,
        "Creature",
        color_identity_mask=identity,
        can_be_commander=True,
        **fields,
    )


def filler(count: int, identity: int = 0) -> list[CardInfo]:
    return [card(f"Filler {index:02d}", color_identity_mask=identity) for index in range(count)]


def deck_of(
    commanders: list[CardInfo],
    cards: list[CardInfo],
    *,
    copies: dict[str, int] | None = None,
    companion: CardInfo | None = None,
    unknown: dict[str, int] | None = None,
) -> tuple[Deck, dict[uuid.UUID, CardInfo]]:
    copies = copies or {}
    deck = Deck(
        commanders=[item.oracle_id for item in commanders],
        cards={item.oracle_id: copies.get(item.name, 1) for item in cards},
        companion=companion.oracle_id if companion else None,
        unknown=unknown or {},
    )
    every = [*commanders, *cards] + ([companion] if companion else [])
    return deck, {item.oracle_id: item for item in every}
