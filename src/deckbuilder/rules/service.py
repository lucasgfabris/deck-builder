import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from deckbuilder.rules import brackets
from deckbuilder.rules.cards import CardInfo, load_cards, resolve_names
from deckbuilder.rules.decklist import DeckLine
from deckbuilder.rules.ruleset import Ruleset
from deckbuilder.rules.validator import validate
from deckbuilder.rules.violations import Deck, Violation
from deckbuilder.synergy.combos import combos_with, two_card_combo_names


@dataclass(frozen=True)
class ValidationReport:
    deck: Deck
    cards: dict[uuid.UUID, CardInfo]
    violations: list[Violation]
    bracket: int | None
    bracket_report: brackets.BracketReport
    minimum_bracket: int
    ruleset_version: str

    @property
    def valid(self) -> bool:
        return not self.violations


def assemble(
    lines: Sequence[DeckLine],
    resolved: dict[str, uuid.UUID],
    commanders: Sequence[str],
    companion: str | None = None,
) -> Deck:
    """Junta as linhas por carta e tira da lista uma cópia de cada comandante e do companion.
    Comandante que não está na lista entra mesmo assim (a lista pode ter só as 99)."""
    cards: Counter[uuid.UUID] = Counter()
    unknown: Counter[str] = Counter()
    for line in lines:
        oracle_id = resolved.get(line.name)
        if oracle_id is None:
            unknown[line.name] += line.quantity
        else:
            cards[oracle_id] += line.quantity

    def take(name: str) -> uuid.UUID | None:
        oracle_id = resolved.get(name)
        if oracle_id is None:
            unknown[name] += 0
            return None
        if cards[oracle_id] > 0:
            cards[oracle_id] -= 1
        return oracle_id

    commander_ids = [oracle_id for name in commanders if (oracle_id := take(name))]
    companion_id = take(companion) if companion else None
    return Deck(
        commanders=commander_ids,
        cards={oracle_id: count for oracle_id, count in cards.items() if count > 0},
        companion=companion_id,
        unknown=dict(unknown),
    )


def validate_decklist(
    session: Session,
    lines: Sequence[DeckLine],
    commanders: Sequence[str],
    ruleset: Ruleset,
    *,
    companion: str | None = None,
    bracket: int | None = None,
) -> ValidationReport:
    if bracket is not None:
        ruleset.limits(bracket)
    names = [line.name for line in lines] + list(commanders) + ([companion] if companion else [])
    resolved = resolve_names(session, names)
    deck = assemble(lines, resolved, commanders, companion)
    ids = [*deck.commanders, *deck.cards] + ([deck.companion] if deck.companion else [])
    cards = load_cards(session, ids)
    starting = [cards[oracle_id] for oracle_id in [*deck.commanders, *deck.cards]]
    found = combos_with(session, [card.oracle_id for card in starting])
    pairs = (
        None
        if found is None
        else two_card_combo_names(found, {key: card.name for key, card in cards.items()})
    )
    report = brackets.analyze(starting, ruleset, pairs)
    return ValidationReport(
        deck=deck,
        cards=cards,
        violations=validate(deck, ruleset, cards, bracket, pairs),
        bracket=bracket,
        bracket_report=report,
        minimum_bracket=brackets.minimum_bracket(report, ruleset),
        ruleset_version=ruleset.version,
    )
