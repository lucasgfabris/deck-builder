"""R22 a R24 e D15: seleção gulosa por pontuação, com cotas, curva e limites de bracket, e uma
passada de troca no fim. Função pura: o mesmo pedido gera sempre o mesmo deck (R19)."""

import uuid
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from deckbuilder.builder.archetype import Weights
from deckbuilder.builder.candidates import Candidate
from deckbuilder.builder.requests import KEYWORD_KIND, Request, serves, value
from deckbuilder.enrich.ontology import TAG
from deckbuilder.rules import brackets
from deckbuilder.rules.ruleset import Ruleset
from deckbuilder.synergy.combos import ComboInfo
from deckbuilder.synergy.graph import pair_synergy

HIGH_MV = 6
MAX_HIGH_MV = 8
SHORTLIST = 1500
PER_ROLE = 120
PER_THEME = 150
THEME_PHASE_BONUS = 2.0
SYNERGY_SATURATION = 10
SWAP_PASSES = 2
SWAP_MARGIN = 0.5
THEME_CAP = 2.0
MAX_ROLES_COUNTED = 2
EXTRA_ROLE = 0.25
# Temas que quase qualquer carta fornece: depender deles não torna a carta "fora do tema".
GENERIC_THEMES = frozenset(
    {"artifacts", "enchantments", "graveyard", "combat", "lifegain", "lands"}
)


@dataclass(frozen=True)
class Selection:
    cards: list[Candidate]
    scores: dict[uuid.UUID, float]
    role_counts: dict[str, int]
    warnings: list[str] = field(default_factory=list)
    served: dict[str, int] = field(default_factory=dict)  # cartas por tema pedido


@dataclass
class Context:
    commanders: Sequence[Candidate]
    themes: Mapping[str, float]
    quotas: Mapping[str, int]
    weights: Weights
    ruleset: Ruleset
    bracket: int
    rarity: Mapping[str, float]
    combos: Sequence[ComboInfo] = ()
    requests: Sequence[Request] = ()
    type_limits: Mapping[str, int] = field(default_factory=dict)  # tipo → máximo no deck


class _State:
    """O que já foi escolhido, com as contagens que a pontuação consulta."""

    def __init__(self, served: Callable[[Candidate], frozenset[str]] | None = None) -> None:
        self.chosen: dict[uuid.UUID, Candidate] = {}
        self._served = served or (lambda _: frozenset())
        self.served: Counter[str] = Counter()
        self.roles: Counter[str] = Counter()
        self.provided: Counter[str] = Counter()
        self.consumed: Counter[str] = Counter()
        self.types: Counter[str] = Counter()
        self.high = 0

    def add(self, card: Candidate) -> None:
        self.chosen[card.oracle_id] = card
        self._count(card, 1)

    def remove(self, card: Candidate) -> None:
        del self.chosen[card.oracle_id]
        self._count(card, -1)

    def _count(self, card: Candidate, step: int) -> None:
        for role in card.roles:
            self.roles[role] += step
        for kind in card.card.types:
            self.types[kind] += step
        for theme in card.themes.provides:
            self.provided[theme] += step
        for theme in card.themes.consumes:
            self.consumed[theme] += step
        for theme in self._served(card):
            self.served[theme] += step
        if card.card.cmc >= HIGH_MV:
            self.high += step


def _order(item: tuple[float, Candidate]) -> tuple[float, str, str]:
    value, card = item
    return (-value, card.name, str(card.oracle_id))


class Selector:
    def __init__(self, context: Context) -> None:
        self.context = context
        self._static: dict[uuid.UUID, float] = {}
        self._two_card = [combo for combo in context.combos if len(combo.cards) == 2]
        self._combo_cards = {oracle_id for combo in self._two_card for oracle_id in combo.cards}
        self._wanted = set(context.themes)
        for commander in context.commanders:
            self._wanted |= commander.themes.provides | commander.themes.consumes
        self._served_cache: dict[uuid.UUID, frozenset[str]] = {}
        # Mecânica com tribo: só vale o que chega à tribo (requests.category).
        self._scoped = {
            r.theme: r for r in context.requests if r.kind == KEYWORD_KIND and r.subject is not None
        }
        self._requests = {r.theme: r for r in context.requests}
        self._values: dict[tuple[uuid.UUID, str], float] = {}

    def served(self, card: Candidate) -> frozenset[str]:
        """Temas pedidos aos quais a carta serve."""
        found = self._served_cache.get(card.oracle_id)
        if found is None:
            found = frozenset(r.theme for r in self.context.requests if serves(card, r))
            self._served_cache[card.oracle_id] = found
        return found

    def value(self, card: Candidate, theme: str) -> float:
        """Quanto a carta vale para a meta do tema pedido (requests.value)."""
        key = (card.oracle_id, theme)
        if key not in self._values:
            self._values[key] = value(card, self._requests[theme])
        return self._values[key]

    def theme_score(self, card: Candidate) -> float:
        total = 0.0
        for theme, weight in self.context.themes.items():
            if theme in self._scoped:
                total += weight * min(self.value(card, theme), 1.2)
                continue
            if theme.startswith(TAG):
                total += weight * (theme.removeprefix(TAG) in card.card.tags)
                continue
            consumes = theme in card.themes.consumes
            provides = theme in card.themes.provides
            total += weight * (consumes + 0.8 * provides)
        return min(total, THEME_CAP)

    def _off_theme(self, card: Candidate) -> float:
        """Carta que depende de um tema que o deck não tem (um lorde de outra tribo)."""
        needs = card.themes.consumes - self._wanted - GENERIC_THEMES
        if not needs or card.themes.provides & self._wanted:
            return 0.0
        return 2.0 if any(theme.startswith("tribal:") for theme in needs) else 1.0

    def static_score(self, card: Candidate) -> float:
        """A parte da pontuação que não depende do que já foi escolhido."""
        cached = self._static.get(card.oracle_id)
        if cached is None:
            w = self.context.weights
            commander = sum(
                pair_synergy(card.themes, other.themes, self.context.rarity)
                for other in self.context.commanders
            )
            cached = (
                w.theme * self.theme_score(card)
                + w.commander * min(commander, 2.0)
                + w.popularity * card.popularity
                - w.curve * max(0.0, card.card.cmc - 3)
                - w.off_theme * self._off_theme(card)
            )
            self._static[card.oracle_id] = cached
        return cached

    def _synergy(self, card: Candidate, state: _State) -> float:
        total = 0.0
        for themes, partners in (
            (card.themes.provides, state.consumed),
            (card.themes.consumes, state.provided),
        ):
            for theme in themes:
                focus = 1.0 if theme in self.context.themes else 0.25
                found = min(partners[theme], SYNERGY_SATURATION) / SYNERGY_SATURATION
                total += focus * self.context.rarity.get(theme, 0.05) * found
        return min(total, 2.0)

    def _role_bonus(self, card: Candidate, state: _State) -> float:
        bonus = 0.0
        for role in card.roles:
            quota = self.context.quotas.get(role, 0)
            if not quota:
                continue
            have = state.roles[role]
            if have < quota:
                bonus += 0.5 + 0.5 * (quota - have) / quota
            elif role in ("board_wipe", "counterspell") and have >= quota + 2:
                bonus -= 0.75
        return min(bonus, 1.5)

    def role_score(self, card: Candidate, state: _State, roles: set[str] | None = None) -> float:
        """Fase das cotas (R22): pesa mais a função e a popularidade, para os staples de ramp,
        compra e remoção entrarem antes das cartas do tema que só fazem isso de lado. `roles`
        são as funções que contam; sem ele, as que ainda estão abaixo da cota."""
        w = self.context.weights
        if roles is None:
            roles = self._deficit(state)
        missing = len(card.roles & roles)
        if not missing:
            return float("-inf")
        return (
            w.role * (1 + EXTRA_ROLE * (min(missing, MAX_ROLES_COUNTED) - 1))
            + 3 * w.popularity * card.popularity
            + 0.5 * w.theme * self.theme_score(card)
            + w.synergy * self._synergy(card, state)
            - w.curve * max(0.0, card.card.cmc - 2)
            - w.off_theme * self._off_theme(card)
        )

    def score(self, card: Candidate, state: _State) -> float:
        w = self.context.weights
        return (
            self.static_score(card)
            + w.synergy * self._synergy(card, state)
            + w.role * self._role_bonus(card, state)
        )

    def violates(self, card: Candidate, state: _State) -> bool:
        """Se a carta estoura um limite do bracket junto do que já está no deck."""
        info = card.card
        ruleset = self.context.ruleset
        # Só cartas desses grupos podem estourar limite; as outras nem precisam ser conferidas.
        if not (
            info.game_changer
            or ruleset.extra_turns.tag in info.tags
            or ruleset.mass_land_denial.tag in info.tags
            or card.oracle_id in self._combo_cards
        ):
            return False
        deck = [other.card for other in (*self.context.commanders, *state.chosen.values())]
        report = brackets.analyze([*deck, info], ruleset, self._pairs(card, state))
        return bool(brackets.check(report, ruleset, self.context.bracket))

    def over_limit(self, card: Candidate, state: _State) -> bool:
        """Se a carta passa do limite de algum tipo pedido ("no máximo 5 criaturas")."""
        limits = self.context.type_limits
        return any(state.types[kind] >= limits[kind] for kind in card.card.types if kind in limits)

    def _pairs(self, card: Candidate, state: _State) -> list[str]:
        present = {card.oracle_id, *state.chosen, *(c.oracle_id for c in self.context.commanders)}
        return [combo.id for combo in self._two_card if combo.cards <= present]

    def shortlist(self, pool: Sequence[Candidate]) -> list[Candidate]:
        """Corta o pool antes da seleção: as melhores no geral e as melhores de cada função."""
        ranked = sorted(((self.static_score(c), c) for c in pool), key=_order)
        keep = {card.oracle_id: card for _, card in ranked[:SHORTLIST]}
        empty = _State()
        by_role = sorted(((self.role_score(c, empty), c) for c in pool if c.roles), key=_order)
        for role in self.context.quotas:
            for _, card in [item for item in by_role if role in item[1].roles][:PER_ROLE]:
                keep[card.oracle_id] = card
        for request in self.context.requests:
            matching = [card for _, card in ranked if request.theme in self.served(card)]
            for card in matching[:PER_THEME]:
                keep[card.oracle_id] = card
        return sorted(keep.values(), key=lambda c: (c.name, str(c.oracle_id)))

    def _best(
        self,
        pool: Sequence[Candidate],
        state: _State,
        required: set[str] | None = None,
        floor: float = float("-inf"),
        scorer: Callable[[Candidate, _State], float] | None = None,
    ) -> Candidate | None:
        """A melhor carta que cabe, com pontuação acima de `floor`."""
        scorer = scorer or self.score
        ranked = []
        for card in pool:
            if card.oracle_id in state.chosen:
                continue
            if card.card.cmc >= HIGH_MV and state.high >= MAX_HIGH_MV:
                continue
            if required is not None and not card.roles & required:
                continue
            if self.over_limit(card, state):
                continue
            value = scorer(card, state)
            if value > floor:
                ranked.append((value, card))
        for _, card in sorted(ranked, key=_order):
            if not self.violates(card, state):
                return card
        return None

    def _deficit(self, state: _State) -> set[str]:
        return {role for role, quota in self.context.quotas.items() if state.roles[role] < quota}

    def _theme_deficit(self, state: _State) -> set[str]:
        return {r.theme for r in self.context.requests if state.served[r.theme] < r.target}

    def _target(self, theme: str) -> int:
        return next((r.target for r in self.context.requests if r.theme == theme), 0)

    def select(
        self, pool: Sequence[Candidate], slots: int, include: Sequence[Candidate] = ()
    ) -> Selection:
        """`slots` cartas não terreno, contando as obrigatórias de `include`."""
        state = _State(self.served)
        forced = {card.oracle_id for card in include}
        for card in include:
            state.add(card)
        commanders = {card.oracle_id for card in self.context.commanders}
        eligible = [
            card for card in pool if not card.is_land and card.oracle_id not in commanders | forced
        ]
        shortlist = self.shortlist(eligible)
        role_picks: set[uuid.UUID] = set()
        while len(state.chosen) < slots and (deficit := self._deficit(state)):
            best = self._best(shortlist, state, required=deficit, scorer=self.role_score)
            if best is None:
                break
            state.add(best)
            role_picks.add(best.oracle_id)
        # Metas dos temas pedidos: quem cobre mais de um tema que falta vem primeiro.
        while len(state.chosen) < slots and (missing := self._theme_deficit(state)):

            def theme_scorer(card: Candidate, current: _State, want: set[str] = missing) -> float:
                covered = sum(self.value(card, theme) for theme in self.served(card) & want)
                if not covered:
                    return float("-inf")
                return self.score(card, current) + THEME_PHASE_BONUS * covered

            best = self._best(shortlist, state, scorer=theme_scorer)
            if best is None:
                break
            state.add(best)
        while len(state.chosen) < slots:
            best = self._best(shortlist, state)
            if best is None:
                break
            state.add(best)
        self._swap(shortlist, state, forced, role_picks)

        warnings = [
            f"Cota de {role} não fechada: {state.roles[role]} de {quota}."
            for role, quota in self.context.quotas.items()
            if state.roles[role] < quota
        ]
        cards = sorted(state.chosen.values(), key=lambda c: (c.card.cmc, c.name))
        scores = {}
        for card in cards:
            state.remove(card)
            scores[card.oracle_id] = self.score(card, state)
            state.add(card)
        served = {r.theme: state.served[r.theme] for r in self.context.requests}
        return Selection(cards, scores, dict(+state.roles), warnings, served)

    def _swap(
        self,
        pool: Sequence[Candidate],
        state: _State,
        forced: set[uuid.UUID],
        role_picks: set[uuid.UUID],
    ) -> None:
        """Troca uma carta por outra bem melhor que não derrube nenhuma cota. Carta escolhida
        para uma cota só sai por outra melhor naquela função, pela mesma conta (R22)."""
        for _ in range(SWAP_PASSES):
            swapped = False
            for card in sorted(state.chosen.values(), key=lambda c: (c.name, str(c.oracle_id))):
                if card.oracle_id in forced:
                    continue
                state.remove(card)
                needed = {
                    role
                    for role in card.roles
                    if state.roles[role] < self.context.quotas.get(role, 0)
                }
                if card.oracle_id in role_picks:
                    needed |= card.roles & self.context.quotas.keys()
                # Não deixa um tema pedido cair abaixo da meta.
                themes = {t for t in self.served(card) if state.served[t] < self._target(t)}

                def scorer(other: Candidate, current: _State, roles: set[str] = needed) -> float:
                    if roles:
                        return self.role_score(other, current, roles)
                    return self.score(other, current)

                floor = scorer(card, state) + SWAP_MARGIN
                options = [
                    c
                    for c in pool
                    if needed <= c.roles
                    and themes <= self.served(c)
                    and c.oracle_id != card.oracle_id
                ]
                best = self._best(options, state, floor=floor, scorer=scorer)
                state.add(best or card)
                if best and card.oracle_id in role_picks:
                    role_picks.add(best.oracle_id)
                swapped = swapped or best is not None
            if not swapped:
                return
