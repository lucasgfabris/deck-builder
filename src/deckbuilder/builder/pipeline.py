"""Etapa 7: ideia → deck validado (R18 a R25)."""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from deckbuilder.builder.archetype import Archetype, choose_archetype
from deckbuilder.builder.candidates import Candidate, load_candidates
from deckbuilder.builder.commander import ALTERNATIVES, choose_commander
from deckbuilder.builder.manabase import Manabase, build_manabase, land_count
from deckbuilder.builder.requests import CATEGORIES, Request, build_requests, category
from deckbuilder.builder.selector import Context, Selection, Selector
from deckbuilder.builder.spec import DeckSpec, ThemeWeight
from deckbuilder.db.models import IngestionRun, RunStatus
from deckbuilder.enrich.ontology import ANY_TRIBE, TRIBAL, Ontology
from deckbuilder.rules import brackets
from deckbuilder.rules.cards import CardInfo, load_cards, resolve_names
from deckbuilder.rules.ruleset import Ruleset
from deckbuilder.rules.validator import DECK_SIZE, validate
from deckbuilder.rules.violations import Deck, Violation
from deckbuilder.synergy.combos import (
    ComboInfo,
    combos_with,
    two_card_combo_names,
    two_card_combos,
)
from deckbuilder.synergy.graph import rarity

MAX_ATTEMPTS = 50
ROLE_BOOST = 3
COMMANDER_THEME_WEIGHT = 0.7


class BuildError(Exception):
    pass


def vetoed(card: Candidate, spec: DeckSpec) -> bool:
    """Carta de um tipo que o pedido deixou de fora ("sem criaturas")."""
    return bool(card.card.types & spec.excluded_types())


@dataclass(frozen=True)
class Coverage:
    """Quanto do deck serve a um tema pedido, comparado à meta."""

    theme: str
    target: int
    count: int
    available: int  # cartas do pool, nas cores do deck, que serviriam
    groups: dict[str, list[str]] = field(default_factory=dict)  # categoria → cartas

    @property
    def met(self) -> bool:
        return self.count >= self.target


@dataclass(frozen=True)
class BuildResult:
    spec: DeckSpec
    archetype: str
    commanders: list[Candidate]
    alternatives: list[Candidate]
    spells: list[Candidate]
    lands: list[Candidate]
    basics: dict[str, Candidate]
    basic_counts: dict[str, int]
    scores: dict[uuid.UUID, float]
    themes: dict[str, float]
    quotas: dict[str, int]
    role_counts: dict[str, int]
    combos: list[ComboInfo]
    identity: int
    minimum_bracket: int
    bracket_report: brackets.BracketReport
    ruleset_version: str
    data_versions: dict[str, datetime | None]
    warnings: list[str] = field(default_factory=list)
    coverage: list[Coverage] = field(default_factory=list)

    @property
    def size(self) -> int:
        return (
            len(self.commanders)
            + len(self.spells)
            + len(self.lands)
            + sum(self.basic_counts.values())
        )


def data_versions(session: Session) -> dict[str, datetime | None]:
    versions: dict[str, datetime | None] = {}
    for source, dataset, updated_at in session.execute(
        select(IngestionRun.source, IngestionRun.dataset, IngestionRun.updated_at)
        .where(IngestionRun.status == RunStatus.SUCCESS, IngestionRun.loaded_at.is_not(None))
        .order_by(IngestionRun.updated_at)
    ):
        versions[f"{source}/{dataset}"] = updated_at
    return versions


def _themes(
    spec: DeckSpec, archetype: Archetype, commanders: Sequence[Candidate]
) -> dict[str, float]:
    themes: dict[str, float] = {}
    for item in spec.themes:
        themes[item.theme] = max(themes.get(item.theme, 0.0), item.weight)
    for theme, weight in archetype.themes.items():
        themes[theme] = max(themes.get(theme, 0.0), weight * 0.6)
    if not spec.themes:
        # Sem tema no pedido, o deck se monta em volta do que o comandante pede.
        for commander in commanders:
            for theme in commander.themes.consumes:
                themes[theme] = max(themes.get(theme, 0.0), COMMANDER_THEME_WEIGHT)
    return themes


def _resolve_tribe(
    spec: DeckSpec, commanders: Sequence[Candidate], pool: Sequence[Candidate]
) -> DeckSpec:
    """ "Tribal" sem tribo: a tribo que o comandante pede (ou é), a com mais cartas no pool."""
    asked = {t for c in commanders for t in c.themes.consumes if t.startswith(TRIBAL)}
    owned = {t for c in commanders for t in c.themes.provides if t.startswith(TRIBAL)}
    options = asked or owned
    themes = [item for item in spec.themes if item.theme != ANY_TRIBE]
    notes = list(spec.notes)
    if options:
        members = {t: sum(t in card.themes.provides for card in pool) for t in options}
        tribe = max(sorted(options), key=lambda t: members[t])
        position = next(i for i, item in enumerate(spec.themes) if item.theme == ANY_TRIBE)
        themes.insert(position, ThemeWeight(theme=tribe))
        notes.append(f"Tribal sem tribo: usada a do comandante ({tribe.removeprefix(TRIBAL)}).")
    else:
        notes.append("Tribal sem tribo e o comandante não tem tribo: pedido ignorado.")
    return spec.model_copy(update={"themes": themes, "notes": notes})


def _coverage(request: Request, cards: Sequence[Candidate], pool: Sequence[Candidate]) -> Coverage:
    groups: dict[str, list[str]] = {}
    for card in cards:
        if found := category(card, request):
            groups.setdefault(found, []).append(card.name)
    ordered = {key: groups[key] for key in (*CATEGORIES, *sorted(groups)) if key in groups}
    available = sum(1 for card in pool if not card.is_land and category(card, request))
    return Coverage(
        request.theme,
        request.target,
        sum(len(names) for names in ordered.values()),
        available,
        ordered,
    )


class Builder:
    def __init__(
        self,
        session: Session,
        ontology: Ontology,
        archetypes: dict[str, Archetype],
        ruleset: Ruleset,
        progress: Callable[[str], None] | None = None,
    ) -> None:
        self.session = session
        self.ontology = ontology
        self.archetypes = archetypes
        self.ruleset = ruleset
        self.progress = progress or (lambda _: None)

    def _resolve(self, names: Sequence[str], what: str) -> list[uuid.UUID]:
        found = resolve_names(self.session, names)
        missing = [name for name in names if name not in found]
        if missing:
            raise BuildError(f"{what} não encontrado na base: {', '.join(missing)}")
        return [found[name] for name in names]

    def _commanders(
        self, spec: DeckSpec, themes: dict[str, float], requests: Sequence[Request]
    ) -> tuple[list[Candidate], list[Candidate]]:
        if spec.commanders:
            ids = self._resolve(spec.commanders, "comandante")
            found = {
                c.oracle_id: c for c in load_candidates(self.session, None) if c.oracle_id in ids
            }
            chosen = [found[oracle_id] for oracle_id in ids if oracle_id in found]
            if len(chosen) != len(ids):
                raise BuildError("comandante fora do pool (banido ou sem versão em papel)")
            return chosen, []
        pool = load_candidates(self.session, spec.colors)
        deck_pool = [c for c in pool if not vetoed(c, spec)] if spec.excluded_types() else None
        choice = choose_commander(
            pool,
            themes,
            spec.colors,
            requests,
            deck_pool,
            color_count=spec.color_count,
            excluded_colors=spec.excluded_colors,
        )
        if choice is None:
            raise BuildError("nenhum comandante possível com essas cores")
        return [choice.chosen], [card for card, _ in choice.alternatives[:ALTERNATIVES]]

    def build(self, spec: DeckSpec) -> BuildResult:
        self.ruleset.limits(spec.bracket)
        requested = [item.theme for item in spec.themes]
        archetype = choose_archetype(self.archetypes, requested)
        requests = build_requests(requested, archetype.targets)
        self.progress("escolhendo o comandante")
        commanders, alternatives = self._commanders(spec, _themes(spec, archetype, []), requests)
        identity = 0
        for commander in commanders:
            identity |= commander.card.color_identity_mask
        warnings: list[str] = []
        if spec.colors is not None and spec.commanders and spec.colors != identity:
            warnings.append("As cores pedidas não batem com o comandante; valem as do comandante.")
        elif spec.commanders and identity & spec.excluded_colors:
            warnings.append(
                "O comandante tem uma cor que o pedido deixou de fora; vale o comandante."
            )

        self.progress("carregando as cartas")
        excluded = set(self._resolve(spec.exclude, "carta para excluir")) if spec.exclude else set()
        commander_ids = {c.oracle_id for c in commanders}
        legal = [
            card
            for card in load_candidates(self.session, identity)
            if card.oracle_id not in excluded | commander_ids
        ]
        pool = [card for card in legal if not vetoed(card, spec)]
        legal_ids = {card.oracle_id for card in legal}
        if ANY_TRIBE in requested:
            spec = _resolve_tribe(spec, commanders, pool)
            requests = build_requests([item.theme for item in spec.themes], archetype.targets)
        themes = _themes(spec, archetype, commanders)
        by_id = {card.oracle_id: card for card in pool}
        include: list[Candidate] = []
        for name, oracle_id in zip(
            spec.include, self._resolve(spec.include, "carta pedida"), strict=True
        ):
            if oracle_id in commander_ids:
                continue
            if oracle_id in legal_ids and oracle_id not in by_id:
                warnings.append(f"{name} ficou de fora: o pedido não quer cartas desse tipo.")
                continue
            if oracle_id not in by_id:
                warnings.append(
                    f"{name} ficou de fora: não cabe na identidade de cor ou não é legal."
                )
                continue
            include.append(by_id[oracle_id])

        quotas = dict(archetype.quotas)
        for role in spec.roles:
            quotas[role] = quotas.get(role, 0) + ROLE_BOOST
        weights = archetype.weights or self.archetypes["default"].weights
        assert weights is not None
        context = Context(
            commanders=commanders,
            themes=themes,
            quotas=quotas,
            weights=weights,
            ruleset=self.ruleset,
            bracket=spec.bracket,
            rarity=rarity(card.themes for card in pool),
            combos=[
                c for c in two_card_combos(self.session) if c.cards <= set(by_id) | commander_ids
            ],
            requests=requests,
            type_limits=spec.type_limits,
        )

        self.progress("escolhendo as cartas")
        for _ in range(MAX_ATTEMPTS):
            result, violations = self._attempt(context, pool, include, archetype, commanders)
            if not violations:
                break
            # R18: tira a carta que viola e tenta de novo.
            names = {violation.card for violation in violations if violation.card}
            bad = {card.oracle_id for card in pool if card.name in names}
            include = [card for card in include if card.oracle_id not in bad]
            if not bad:
                raise BuildError("deck inválido: " + "; ".join(str(v) for v in violations))
            pool = [card for card in pool if card.oracle_id not in bad]
        else:
            raise BuildError(f"deck inválido depois de {MAX_ATTEMPTS} tentativas")

        selection, manabase, report, _ = result
        coverage = [_coverage(r, [*commanders, *selection.cards], pool) for r in requests]
        for item in coverage:
            if not item.met:
                label = self.ontology.theme_label(item.theme)
                hint = (
                    f"; nas cores do deck só {item.available} cartas servem"
                    if item.available < item.target
                    else ""
                )
                warnings.append(
                    f"Meta não fechada: {label} com {item.count} de {item.target} cartas{hint}."
                )
        basics = self._basics(manabase.basics)
        every = [c.oracle_id for c in (*commanders, *selection.cards, *manabase.nonbasic)]
        found = combos_with(self.session, every) or []
        return BuildResult(
            spec=spec,
            archetype=archetype.name,
            commanders=list(commanders),
            alternatives=alternatives,
            spells=selection.cards,
            lands=manabase.nonbasic,
            basics=basics,
            basic_counts=manabase.basics,
            scores=selection.scores,
            themes=themes,
            quotas=quotas,
            role_counts=selection.role_counts,
            combos=found,
            identity=identity,
            minimum_bracket=brackets.minimum_bracket(report, self.ruleset),
            bracket_report=report,
            ruleset_version=self.ruleset.version,
            data_versions=data_versions(self.session),
            warnings=warnings + selection.warnings,
            coverage=coverage,
        )

    def _basics(self, counts: dict[str, int]) -> dict[str, Candidate]:
        names = sorted(counts)
        ids = self._resolve(names, "básico") if names else []
        cards = load_cards(self.session, ids)
        return {
            name: Candidate(card=cards[oracle_id], front_name=name)
            for name, oracle_id in zip(names, ids, strict=True)
        }

    def _attempt(
        self,
        context: Context,
        pool: list[Candidate],
        include: list[Candidate],
        archetype: Archetype,
        commanders: list[Candidate],
    ) -> tuple[
        tuple[Selection, Manabase, brackets.BracketReport, list[ComboInfo]], list[Violation]
    ]:
        selector = Selector(context)
        forced_lands = [card for card in include if card.is_land]
        forced_spells = [card for card in include if not card.is_land]
        open_slots = DECK_SIZE - len(commanders)
        selection = selector.select(pool, open_slots - archetype.lands, forced_spells)
        lands = land_count(selection.cards, archetype.lands)
        if lands != archetype.lands:
            selection = selector.select(pool, open_slots - lands, forced_spells)

        identity = 0
        for commander in commanders:
            identity |= commander.card.color_identity_mask
        base = [c.card for c in (*commanders, *selection.cards)]

        def allowed(card: Candidate, chosen: list[Candidate]) -> bool:
            deck = base + [c.card for c in chosen] + [card.card]
            present = {c.oracle_id for c in deck}
            pairs = [combo.id for combo in context.combos if combo.cards <= present]
            return not brackets.check(
                brackets.analyze(deck, self.ruleset, pairs), self.ruleset, context.bracket
            )

        manabase = build_manabase(
            pool,
            selection.cards,
            identity,
            open_slots - len(selection.cards),
            selector.theme_score,
            allowed,
            forced_lands,
        )
        violations, report, found = self._validate(commanders, selection.cards, manabase, context)
        return (selection, manabase, report, found), violations

    def _validate(
        self,
        commanders: list[Candidate],
        spells: list[Candidate],
        manabase: Manabase,
        context: Context,
    ) -> tuple[list[Violation], brackets.BracketReport, list[ComboInfo]]:
        basics = self._basics(manabase.basics)
        cards: dict[uuid.UUID, CardInfo] = {
            c.oracle_id: c.card for c in (*commanders, *spells, *manabase.nonbasic)
        }
        counts = {c.oracle_id: 1 for c in (*spells, *manabase.nonbasic)}
        for name, quantity in manabase.basics.items():
            card = basics[name].card
            cards[card.oracle_id] = card
            counts[card.oracle_id] = counts.get(card.oracle_id, 0) + quantity
        deck = Deck(commanders=[c.oracle_id for c in commanders], cards=counts)
        present = set(cards)
        found = [combo for combo in context.combos if combo.cards <= present]
        names = {oracle_id: card.name for oracle_id, card in cards.items()}
        pairs = two_card_combo_names(found, names)
        violations = validate(deck, self.ruleset, cards, context.bracket, pairs)
        report = brackets.analyze(
            [cards[oracle_id] for oracle_id in (*deck.commanders, *deck.cards)], self.ruleset, pairs
        )
        return violations, report, found
