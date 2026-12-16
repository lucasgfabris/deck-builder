from typing import Any

from deckbuilder.normalize.scryfall_models import ScryfallCard


def printing_row(card: ScryfallCard) -> dict[str, Any]:
    return {
        "scryfall_id": card.id,
        "oracle_id": card.resolved_oracle_id,
        "set": card.set,
        "collector_number": card.collector_number,
        "lang": card.lang,
        "released_at": card.released_at,
        "games": card.games,
        "digital": card.digital,
        "prices": card.prices,
    }
