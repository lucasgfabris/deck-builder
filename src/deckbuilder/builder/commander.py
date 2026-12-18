"""R21: sem comandante no pedido, escolhe o que mais combina com os temas e as cores.

Com mais de um tema pedido, o comandante precisa servir a todos (pesa o pior encaixe, não a
soma), e as cores dele precisam ter cartas suficientes para fechar a meta de cada tema.

Com tipos de carta vetados ("sem criaturas"), as contas usam só o que sobra, e o comandante
precisa achar ali cartas para os temas que ele mesmo pede."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from deckbuilder.builder.candidates import Candidate
from deckbuilder.builder.requests import SOURCES_KIND, Request, serves
from deckbuilder.enrich.ontology import ANY_TRIBE, KEYWORD, TAG, TRIBAL

ALTERNATIVES = 3
MASKS = 32
SUPPLY_TARGET = 30  # cartas de um tema, nas cores do comandante, para o encaixe ser pleno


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


class _Providers:
    """Quantas cartas fornecem cada tema dentro de cada identidade de cor."""

    def __init__(self, pool: Sequence[Candidate]) -> None:
        self._by_mask: list[Counter[str]] = [Counter() for _ in range(MASKS)]
        for card in pool:
            if not card.is_land:
                self._by_mask[card.card.color_identity_mask & (MASKS - 1)].update(
                    card.themes.provides
                )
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


class Supply:
    """O que sobra de cada tema quando o pedido veta tipos de carta. Um tema que vive de
    criaturas (aristocratas) perde a maior parte das cartas num deck sem criaturas."""

    def __init__(self, pool: Sequence[Candidate], deck_pool: Sequence[Candidate]) -> None:
        self._all = _Providers(pool)
        self._kept = _Providers(deck_pool)

    def fit(self, card: Candidate) -> float:
        """0 a 1: pelos temas que o comandante pede, quantas cartas sobram e que parte delas."""
        wanted = [t for t in card.themes.consumes if not t.startswith((KEYWORD, TAG))]
        if not wanted:
            return 0.0
        identity = card.card.color_identity_mask
        kept, every = self._kept.within(identity), self._all.within(identity)
        total = 0.0
        for theme in wanted:
            if every[theme]:
                total += min(kept[theme] / SUPPLY_TARGET, 1.0) * kept[theme] / every[theme]
        return total / len(wanted)


def commander_score(
    card: Candidate,
    themes: Mapping[str, float],
    requests: Sequence[Request] = (),
    depth: Depth | None = None,
    supply: Supply | None = None,
) -> float:
    fit = sum(weight * theme_fit(card, theme) for theme, weight in themes.items())
    score = 3.0 * fit + 1.5 * card.popularity
    asked = [r for r in requests if r.kind != SOURCES_KIND]
    if len(asked) > 1:
        score += 3.0 * min(theme_fit(card, r.theme) for r in asked)
    if depth is not None:
        score += 4.0 * depth.score(card.card.color_identity_mask)
    if supply is not None:
        score += 4.0 * supply.fit(card)
    return score


def choose_commander(
    pool: Sequence[Candidate],
    themes: Mapping[str, float],
    identity: int | None,
    requests: Sequence[Request] = (),
    deck_pool: Sequence[Candidate] | None = None,
    color_count: int | None = None,
    excluded_colors: int = 0,
) -> CommanderChoice | None:
    """Com cores pedidas, só comandantes com exatamente essa identidade (se houver algum).
    `deck_pool` é o que pode entrar nas 99 quando difere de `pool` (tipos vetados).
    `color_count` ("quatro cores") e `excluded_colors` ("sem azul") restringem a identidade."""
    eligible = [
        card
        for card in pool
        if card.card.can_be_commander
        and not card.card.color_identity_mask & excluded_colors
        and (color_count is None or (card.card.color_identity_mask & 31).bit_count() == color_count)
    ]
    if identity is not None:
        exact = [card for card in eligible if card.card.color_identity_mask == identity]
        eligible = exact or eligible
    cards = pool if deck_pool is None else deck_pool
    depth = Depth(cards, requests) if requests else None
    supply = Supply(pool, deck_pool) if deck_pool is not None else None
    ranked = sorted(
        ((commander_score(card, themes, requests, depth, supply), card) for card in eligible),
        key=lambda item: (-item[0], item[1].name, str(item[1].oracle_id)),
    )
    if not ranked:
        return None
    (score, chosen), *rest = ranked
    return CommanderChoice(chosen, score, [(card, value) for value, card in rest[:ALTERNATIVES]])
