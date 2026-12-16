"""R25: não-básicos que ajudam as cores do deck e básicos na proporção dos pips."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from deckbuilder.builder.candidates import Candidate
from deckbuilder.normalize.colors import COLOR_BITS, WUBRG

BASIC_NAMES = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}
WASTES = "Wastes"
# Quantos não-básicos, e quantos deles sem mana colorida, pelo número de cores do deck.
NONBASIC = {0: 10, 1: 8, 2: 15, 3: 21, 4: 25, 5: 27}
MAX_COLORLESS = {0: 40, 1: 6, 2: 4, 3: 3, 4: 2, 5: 2}
# Fetch precisa de básico para buscar: com muitos, faltam alvos.
MAX_FETCHES = 5
_SYMBOL = re.compile(r"\{([^}]+)\}")
_TAPPED = re.compile(r"enters (?:the battlefield )?tapped(?! unless)", re.IGNORECASE)
_TYPES = re.compile(r"\b(Plains|Island|Swamp|Mountain|Forest)\b")
_SEARCH = "Search your library for"


@dataclass(frozen=True)
class Manabase:
    nonbasic: list[Candidate]
    basics: dict[str, int]  # nome do básico → quantidade


def count_pips(cards: Sequence[Candidate]) -> dict[str, float]:
    """Pips por cor nos custos; o híbrido vale metade para cada cor."""
    pips = dict.fromkeys(WUBRG, 0.0)
    for card in cards:
        for symbol in _SYMBOL.findall(card.card.mana_cost):
            share = 0.5 if "/" in symbol else 1.0
            for part in symbol.split("/"):
                if part in pips:
                    pips[part] += share
    return pips


def land_count(cards: Sequence[Candidate], default: int = 37) -> int:
    """R22: um a menos com curva baixa, um a mais com curva alta."""
    if not cards:
        return default
    average = sum(card.card.cmc for card in cards) / len(cards)
    if average <= 2.5:
        return default - 1
    return default + 1 if average >= 3.5 else default


def _wrong_fetch(card: Candidate, identity: int) -> bool:
    """Terreno que busca só tipos de cores que o deck não tem."""
    if _SEARCH not in card.card.oracle_text:
        return False
    found = set(_TYPES.findall(card.card.oracle_text))
    named = [color for color, basic in BASIC_NAMES.items() if basic in found]
    return bool(named) and not any(COLOR_BITS[color] & identity for color in named)


def land_score(card: Candidate, identity: int, theme_score: float) -> float:
    colors = bin(identity).count("1")
    produced = bin(card.produced_mana_mask & identity).count("1")
    text = card.card.oracle_text
    score = 4.0 * card.popularity + theme_score
    if colors >= 2:
        fetches = _SEARCH in text and not _wrong_fetch(card, identity)
        if produced >= 2 or fetches:
            score += 4.0 + 0.5 * max(produced - 2, 0)
    if _TAPPED.search(text):
        score -= 2.0
    return score


def build_manabase(
    pool: Sequence[Candidate],
    spells: Sequence[Candidate],
    identity: int,
    total: int,
    theme_score: Callable[[Candidate], float],
    allowed: Callable[[Candidate, list[Candidate]], bool],
    include: Sequence[Candidate] = (),
) -> Manabase:
    """`total` terrenos. `allowed` recusa o que estoura o bracket."""
    colors = bin(identity).count("1")
    nonbasic = list(include)
    taken = {card.oracle_id for card in nonbasic}
    colorless = fetched = 0
    wanted = max(min(NONBASIC[colors], total), len(nonbasic))
    ranked = sorted(
        (
            card
            for card in pool
            if card.is_land
            and not card.card.is_basic
            and card.oracle_id not in taken
            and not _wrong_fetch(card, identity)
        ),
        key=lambda c: (-land_score(c, identity, theme_score(c)), c.name, str(c.oracle_id)),
    )
    for card in ranked:
        if len(nonbasic) >= wanted:
            break
        fetches = _SEARCH in card.card.oracle_text
        only_colorless = not card.produced_mana_mask & identity and not fetches
        if only_colorless and colorless >= MAX_COLORLESS[colors]:
            continue
        if fetches and fetched >= MAX_FETCHES:
            continue
        if not allowed(card, nonbasic):
            continue
        colorless += only_colorless
        fetched += fetches
        nonbasic.append(card)
    return Manabase(nonbasic, split_basics(spells, identity, total - len(nonbasic)))


def split_basics(spells: Sequence[Candidate], identity: int, total: int) -> dict[str, int]:
    """Maiores restos, com pelo menos um básico de cada cor do deck."""
    colors = [color for color in WUBRG if identity & COLOR_BITS[color]]
    if total <= 0:
        return {}
    if not colors:
        return {WASTES: total}
    pips = count_pips(spells)
    weight = {color: pips[color] for color in colors}
    if not sum(weight.values()):
        weight = dict.fromkeys(colors, 1.0)
    colors = sorted(colors, key=lambda c: (-weight[c], WUBRG.index(c)))[:total]
    spare = total - len(colors)
    whole = sum(weight[color] for color in colors) or 1.0
    shares = {color: spare * weight[color] / whole for color in colors}
    counts = {color: 1 + int(shares[color]) for color in colors}
    rest = total - sum(counts.values())
    for color in sorted(colors, key=lambda c: (-(shares[c] % 1), WUBRG.index(c)))[:rest]:
        counts[color] += 1
    return {BASIC_NAMES[color]: counts[color] for color in WUBRG if color in counts}
