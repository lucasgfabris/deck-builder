"""D11: sinergia entre cartas = o que uma fornece e a outra consome.

As arestas são calculadas na hora, a partir das features: materializar todas as do pool daria
dezenas de milhões de linhas (só `spellslinger` liga sete mil fornecedoras a mil consumidoras)."""

import math
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Themes:
    provides: frozenset[str] = frozenset()
    consumes: frozenset[str] = frozenset()


def rarity(cards: Iterable[Themes]) -> dict[str, float]:
    """Peso do tema: raro pesa mais (IDF), normalizado para ficar entre 0 e 1."""
    total = 0
    count: Counter[str] = Counter()
    for themes in cards:
        total += 1
        count.update(themes.provides | themes.consumes)
    if total < 2:
        return {theme: 1.0 for theme in count}
    top = math.log(total)
    return {theme: max(0.05, math.log(total / found) / top) for theme, found in count.items()}


def shared_themes(a: Themes, b: Themes) -> frozenset[str]:
    return (a.provides & b.consumes) | (a.consumes & b.provides)


def pair_synergy(a: Themes, b: Themes, weights: Mapping[str, float]) -> float:
    return sum(weights.get(theme, 0.05) for theme in shared_themes(a, b))
