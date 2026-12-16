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
from deckbuilder.builder.selector import Context, Selection, Selector
from deckbuilder.builder.spec import DeckSpec
from deckbuilder.db.models import CardEmbedding, IngestionRun, RunStatus
from deckbuilder.enrich.ontology import Ontology
from deckbuilder.index.document import CANONICAL, FUNCTIONAL
from deckbuilder.index.embedder import Embedder
from deckbuilder.index.search import CardIndex, SearchFilters, fuse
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
SEMANTIC_DEPTH = 300
ROLE_BOOST = 3
COMMANDER_THEME_WEIGHT = 0.7


class BuildError(Exception):
    pass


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

    @property
    def size(self) -> int:
        return (
            len(self.commanders)
            + len(self.spells)
            + len(self.lands)
            + sum(self.basic_counts.values())
        )


def _semantic_scores(
    session: Session, embedder: Embedder | None, idea: str, identity: int
) -> dict[uuid.UUID, float]:
    """Proximidade da carta com o texto da ideia, de 0 a 1 (0 fora das 300 primeiras)."""
    if not embedder or not idea.strip():
        return {}
    model = session.scalar(select(CardEmbedding.model).limit(1))
    if model != embedder.name:
        return {}
    index = CardIndex(session, embedder)
    vector = embedder.embed_query(idea)
    filters = SearchFilters(identity_mask=identity)
    rankings = [
        index.vector(vector, kind, filters, SEMANTIC_DEPTH) for kind in (CANONICAL, FUNCTIONAL)
    ]
    hits = fuse(rankings)
    if not hits:
        return {}
    top = hits[0].score
    return {hit.oracle_id: hit.score / top for hit in hits}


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


class Builder:
    def __init__(
        self,
        session: Session,
        ontology: Ontology,
        archetypes: dict[str, Archetype],
        ruleset: Ruleset,
        embedder: Embedder | None = None,
        progress: Callable[[str], None] | None = None,
    ) -> None:
        self.session = session
        self.ontology = ontology
        self.archetypes = archetypes
        self.ruleset = ruleset
        self.embedder = embedder
        self.progress = progress or (lambda _: None)

    def _resolve(self, names: Sequence[str], what: str) -> list[uuid.UUID]:
        found = resolve_names(self.session, names)
        missing = [name for name in names if name not in found]
        if missing:
            raise BuildError(f"{what} não encontrado na base: {', '.join(missing)}")
        return [found[name] for name in names]

    def _commanders(
        self, spec: DeckSpec, themes: dict[str, float]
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
        choice = choose_commander(pool, themes, spec.colors)
        if choice is None:
            raise BuildError("nenhum comandante possível com essas cores")
        return [choice.chosen], [card for card, _ in choice.alternatives[:ALTERNATIVES]]

    def build(self, spec: DeckSpec) -> BuildResult:
        self.ruleset.limits(spec.bracket)
        requested = [item.theme for item in spec.themes]
        archetype = choose_archetype(self.archetypes, requested)
        self.progress("escolhendo o comandante")
        commanders, alternatives = self._commanders(spec, _themes(spec, archetype, []))
        identity = 0
        for commander in commanders:
            identity |= commander.card.color_identity_mask
        warnings: list[str] = []
        if spec.colors is not None and spec.commanders and spec.colors != identity:
            warnings.append("As cores pedidas não batem com o comandante; valem as do comandante.")
        themes = _themes(spec, archetype, commanders)

        self.progress("carregando as cartas")
        excluded = set(self._resolve(spec.exclude, "carta para excluir")) if spec.exclude else set()
        commander_ids = {c.oracle_id for c in commanders}
        pool = [
            card
            for card in load_candidates(self.session, identity)
            if card.oracle_id not in excluded | commander_ids
        ]
        by_id = {card.oracle_id: card for card in pool}
        include: list[Candidate] = []
        for name, oracle_id in zip(
            spec.include, self._resolve(spec.include, "carta pedida"), strict=True
        ):
            if oracle_id in commander_ids:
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
        self.progress("buscando cartas parecidas com a ideia")
        semantic = _semantic_scores(self.session, self.embedder, spec.idea, identity)
        context = Context(
            commanders=commanders,
            themes=themes,
            quotas=quotas,
            weights=weights,
            ruleset=self.ruleset,
            bracket=spec.bracket,
            rarity=rarity(card.themes for card in pool),
            semantic=semantic,
            combos=[
                c for c in two_card_combos(self.session) if c.cards <= set(by_id) | commander_ids
            ],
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
