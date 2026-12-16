"""R16: condição de cada companion sobre o deck inicial (as 100 cartas, comandantes incluídos).

Cada função recebe as cartas do deck e devolve as que quebram a condição."""

import re
from collections import Counter
from collections.abc import Callable, Sequence

from deckbuilder.rules.cards import CardInfo

Check = Callable[[Sequence[CardInfo]], list[CardInfo]]

PERMANENT_TYPES = frozenset(
    {"Artifact", "Battle", "Creature", "Enchantment", "Land", "Planeswalker"}
)
CARD_TYPES = PERMANENT_TYPES | {"Instant", "Sorcery", "Kindred"}
KAHEERA_TYPES = frozenset({"Cat", "Elemental", "Nightmare", "Dinosaur", "Beast"})
# Palavras-chave que são habilidades ativadas (Zirda), além do padrão "custo: efeito".
ACTIVATED_KEYWORDS = frozenset(
    {
        "Equip",
        "Fortify",
        "Reconfigure",
        "Crew",
        "Level up",
        "Outlast",
        "Cycling",
        "Ninjutsu",
        "Transmute",
        "Scavenge",
        "Unearth",
        "Embalm",
        "Eternalize",
        "Encore",
        "Channel",
        "Forecast",
        "Transfigure",
        "Boast",
        "Exhaust",
        "Station",
    }
)
_SYMBOL = re.compile(r"\{[^}]+\}")
# "custo: efeito" no começo de uma linha, fora de aspas (habilidade dada a outro objeto).
_ACTIVATED = re.compile(r'^[^"\n:]{1,80}:\s', re.MULTILINE)
_REMINDER = re.compile(r"\([^)]*\)")


def _is_permanent(card: CardInfo) -> bool:
    return bool(card.types & PERMANENT_TYPES)


def _is_land(card: CardInfo) -> bool:
    return "Land" in card.types


def _gyruda(cards: Sequence[CardInfo]) -> list[CardInfo]:
    return [card for card in cards if int(card.cmc) % 2 != 0]


def _obosh(cards: Sequence[CardInfo]) -> list[CardInfo]:
    return [card for card in cards if not _is_land(card) and int(card.cmc) % 2 == 0]


def _keruga(cards: Sequence[CardInfo]) -> list[CardInfo]:
    return [card for card in cards if not _is_land(card) and card.cmc < 3]


def _lurrus(cards: Sequence[CardInfo]) -> list[CardInfo]:
    return [card for card in cards if _is_permanent(card) and card.cmc > 2]


def _jegantha(cards: Sequence[CardInfo]) -> list[CardInfo]:
    def repeats(card: CardInfo) -> bool:
        return any(
            count > 1
            for cost in card.mana_cost.split(" // ")
            for count in Counter(_SYMBOL.findall(cost)).values()
        )

    return [card for card in cards if repeats(card)]


def _kaheera(cards: Sequence[CardInfo]) -> list[CardInfo]:
    return [
        card
        for card in cards
        if "Creature" in card.types
        and "Changeling" not in card.keywords
        and not card.subtypes & KAHEERA_TYPES
    ]


def _umori(cards: Sequence[CardInfo]) -> list[CardInfo]:
    nonland = [card for card in cards if not _is_land(card)]
    if not nonland:
        return []
    shared = Counter(kind for card in nonland for kind in card.types & CARD_TYPES)
    best = max(shared.values(), default=0)
    if best == len(nonland):
        return []
    common = {kind for kind, count in shared.items() if count == best}
    return [card for card in nonland if not card.types & common]


def _zirda(cards: Sequence[CardInfo]) -> list[CardInfo]:
    def has_activated(card: CardInfo) -> bool:
        if card.is_basic or card.keywords & ACTIVATED_KEYWORDS:
            return True
        return bool(_ACTIVATED.search(_REMINDER.sub("", card.oracle_text)))

    return [card for card in cards if _is_permanent(card) and not has_activated(card)]


def _yorion(cards: Sequence[CardInfo]) -> list[CardInfo]:
    # "Pelo menos vinte cartas acima do mínimo": impossível com exatamente 100.
    return list(cards[:1])


CHECKS: dict[str, tuple[Check, str]] = {
    "Gyruda, Doom of Depths": (_gyruda, "só cartas com valor de mana par"),
    "Jegantha, the Wellspring": (_jegantha, "nenhum símbolo de mana repetido no custo"),
    "Kaheera, the Orphanguard": (
        _kaheera,
        "toda criatura é Cat, Elemental, Nightmare, Dinosaur ou Beast",
    ),
    "Keruga, the Macrosage": (_keruga, "só terrenos e cartas com valor de mana 3 ou mais"),
    "Lurrus of the Dream-Den": (_lurrus, "toda permanente com valor de mana 2 ou menos"),
    "Obosh, the Preypiercer": (_obosh, "só terrenos e cartas com valor de mana ímpar"),
    "Umori, the Collector": (_umori, "toda carta que não é terreno com um tipo em comum"),
    "Yorion, Sky Nomad": (_yorion, "deck 20 cartas acima do mínimo, impossível no Commander"),
    "Zirda, the Dawnwaker": (_zirda, "toda permanente com habilidade ativada"),
}
