"""R21: sem comandante no pedido, escolhe o que mais combina com os temas e as cores.

Com mais de um tema pedido, o comandante precisa servir a todos (pesa o pior encaixe, não a
soma), e as cores dele precisam ter cartas suficientes para fechar a meta de cada tema."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from deckbuilder.builder.candidates import Candidate
from deckbuilder.builder.requests import SOURCES_KIND, Request, serves
from deckbuilder.enrich.ontology import ANY_TRIBE, KEYWORD, TAG, TRIBAL

ALTERNATIVES = 3
MASKS = 32


@dataclass(frozen=True)
class CommanderChoice:
    chosen: Candidate
    score: float
    alternatives: list[tuple[Candidate, float]]


def theme_fit(card: Candidate, theme: str) -> float:
    """Consumir pesa mais que fornecer: é o comandante que pede o deck em volta."""
    provides, consumes = card.themes.provides, card.themes.consumes
    if theme == ANY_TRIBE:
        return max(
            (1.0 if t in consumes else 0.5 for t in provides | consumes if t.startswith(TRIBAL)),
            default=0.0,
        )
    if theme.startswith(TAG):
        return 1.0 if theme.removeprefix(TAG) in card.card.tags else 0.0
    if theme.startswith(KEYWORD):
        name = theme.removeprefix(KEYWORD)
        if any(t.startswith(f"grant:{name}:") for t in provides) or theme in consumes:
            return 1.0
        return 0.5 if f"has:{name}" in provides else 0.0
    return 1.0 * (theme in consumes) + 0.5 * (theme in provides)


class Depth:
    """Quantas cartas do pool servem a cada pedido dentro de cada identidade de cor."""

    def __init__(self, pool: Sequence[Candidate], requests: Sequence[Request]) -> None:
        self.requests = [r for r in requests if r.theme != ANY_TRIBE]
        self._by_mask: list[Counter[str]] = [Counter() for _ in range(MASKS)]
        for card in pool:
            if card.is_land:
                continue
            mask = card.card.color_identity_mask & (MASKS - 1)
            for request in self.requests:
                if serves(card, request):
                    self._by_mask[mask][request.theme] += 1
        self._cache: dict[int, Counter[str]] = {}

    def within(self, identity: int) -> Counter[str]:
        identity &= MASKS - 1
        if identity not in self._cache:
            total: Counter[str] = Counter()
            for mask in range(MASKS):
                if mask & ~identity == 0:
                    total.update(self._by_mask[mask])
            self._cache[identity] = total
        return self._cache[identity]

    def score(self, identity: int) -> float:
        """0 a 1: o pior pedido, com 1 quando há o dobro da meta disponível."""
        if not self.requests:
            return 1.0
        found = self.within(identity)
        return min(min(found[r.theme] / (2 * r.target), 1.0) for r in self.requests)


def commander_score(
    card: Candidate,
    themes: Mapping[str, float],
    requests: Sequence[Request] = (),
    depth: Depth | None = None,
) -> float:
    fit = sum(weight * theme_fit(card, theme) for theme, weight in themes.items())
    score = 3.0 * fit + 1.5 * card.popularity
    asked = [r for r in requests if r.kind != SOURCES_KIND]
    if len(asked) > 1:
        score += 3.0 * min(theme_fit(card, r.theme) for r in asked)
    if depth is not None:
        score += 4.0 * depth.score(card.card.color_identity_mask)
    return score


def choose_commander(
    pool: Sequence[Candidate],
    themes: Mapping[str, float],
    identity: int | None,
    requests: Sequence[Request] = (),
) -> CommanderChoice | None:
    """Com cores pedidas, só comandantes com exatamente essa identidade (se houver algum)."""
    eligible = [card for card in pool if card.card.can_be_commander]
    if identity is not None:
        exact = [card for card in eligible if card.card.color_identity_mask == identity]
        eligible = exact or eligible
    depth = Depth(pool, requests) if requests else None
    ranked = sorted(
        ((commander_score(card, themes, requests, depth), card) for card in eligible),
        key=lambda item: (-item[0], item[1].name, str(item[1].oracle_id)),
    )
    if not ranked:
        return None
    (score, chosen), *rest = ranked
    return CommanderChoice(chosen, score, [(card, value) for value, card in rest[:ALTERNATIVES]])
