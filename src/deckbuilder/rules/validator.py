"""R9 a R18: validação pura do deck, sem acesso ao banco."""

import uuid
from collections import Counter
from collections.abc import Mapping

from deckbuilder.normalize.partner import PartnerKind
from deckbuilder.rules import brackets, companion
from deckbuilder.rules.cards import CardInfo
from deckbuilder.rules.ruleset import Ruleset
from deckbuilder.rules.violations import Deck, Violation, ViolationCode

DECK_SIZE = 100
UNLIMITED = -1
COLORLESS_BASICS = frozenset({"Wastes", "Snow-Covered Wastes"})
_PAIRS = {
    frozenset({PartnerKind.CHOOSE_BACKGROUND, PartnerKind.BACKGROUND}),
    frozenset({PartnerKind.DOCTORS_COMPANION, PartnerKind.DOCTOR}),
}


def validate(
    deck: Deck,
    ruleset: Ruleset,
    cards: Mapping[uuid.UUID, CardInfo],
    bracket: int | None = None,
    two_card_combos: list[str] | None = None,
) -> list[Violation]:
    """Lista de violações (vazia quando o deck é válido). `cards` tem todas as cartas do deck."""
    commanders = [cards[oracle_id] for oracle_id in deck.commanders]
    main = [(cards[oracle_id], quantity) for oracle_id, quantity in deck.cards.items()]
    starting = commanders + [card for card, _ in main]
    violations = [
        Violation(ViolationCode.UNKNOWN_CARD, "não existe na base", name)
        for name in sorted(deck.unknown)
    ]

    if deck.size != DECK_SIZE:
        violations.append(
            Violation(
                ViolationCode.DECK_SIZE,
                f"o deck tem {deck.size} cartas, com os comandantes; precisa de {DECK_SIZE}",
            )
        )
    violations += _check_commanders(commanders)
    identity = 0
    for commander in commanders:
        identity |= commander.color_identity_mask

    companion_card = cards[deck.companion] if deck.companion else None
    others = [card for card, _ in main] + ([companion_card] if companion_card else [])
    violations += _check_identity(others, identity)
    violations += _check_singleton(commanders, main)
    for card in sorted({card.oracle_id: card for card in [*starting, *others]}.values(), key=_name):
        violations += _check_legal(card, ruleset)
    if companion_card:
        violations += _check_companion(companion_card, starting, ruleset)
    if bracket is not None:
        report = brackets.analyze(starting, ruleset, two_card_combos)
        violations += brackets.check(report, ruleset, bracket)
    return violations


def _name(card: CardInfo) -> str:
    return card.name


def _check_commanders(commanders: list[CardInfo]) -> list[Violation]:
    """R10 e R11."""
    if not commanders:
        return [Violation(ViolationCode.COMMANDER_INVALID, "o deck precisa de um comandante")]
    if len(commanders) > 2:
        names = ", ".join(card.name for card in commanders)
        return [Violation(ViolationCode.COMMANDER_INVALID, f"mais de dois comandantes: {names}")]

    violations: list[Violation] = []
    paired_background = len(commanders) == 2 and any(
        card.partner_kind == PartnerKind.CHOOSE_BACKGROUND for card in commanders
    )
    for card in commanders:
        is_background = card.partner_kind == PartnerKind.BACKGROUND
        if not card.can_be_commander and not (is_background and paired_background):
            reason = (
                "Background só é comandante junto de quem tem Choose a Background"
                if is_background
                else "não pode ser comandante"
            )
            violations.append(Violation(ViolationCode.COMMANDER_INVALID, reason, card.name))
    if len(commanders) == 2 and not _valid_pair(*commanders):
        first, second = commanders
        violations.append(
            Violation(
                ViolationCode.PARTNER_INVALID,
                f"{first.name} e {second.name} não formam um par de comandantes",
            )
        )
    return violations


def _valid_pair(first: CardInfo, second: CardInfo) -> bool:
    kinds = (first.partner_kind, second.partner_kind)
    if kinds == (PartnerKind.PARTNER, PartnerKind.PARTNER):
        return True
    if kinds == (PartnerKind.PARTNER_WITH, PartnerKind.PARTNER_WITH):
        return (
            first.partner_with_oracle_id == second.oracle_id
            and second.partner_with_oracle_id == first.oracle_id
        )
    if kinds == (PartnerKind.PARTNER_GROUP, PartnerKind.PARTNER_GROUP):
        return first.partner_value == second.partner_value
    return frozenset(kinds) in _PAIRS


def _check_identity(cards: list[CardInfo], identity: int) -> list[Violation]:
    """R12 e R13."""
    violations = []
    for card in sorted(cards, key=_name):
        if card.color_identity_mask & ~identity:
            violations.append(
                Violation(
                    ViolationCode.COLOR_IDENTITY,
                    "fora da identidade de cor dos comandantes",
                    card.name,
                )
            )
        elif identity == 0 and card.is_basic and card.name not in COLORLESS_BASICS:
            violations.append(
                Violation(
                    ViolationCode.COLOR_IDENTITY,
                    "com identidade incolor o único básico aceito é Wastes",
                    card.name,
                )
            )
    return violations


def _check_singleton(
    commanders: list[CardInfo], main: list[tuple[CardInfo, int]]
) -> list[Violation]:
    """R14. O comandante conta como uma cópia."""
    counts: Counter[uuid.UUID] = Counter({card.oracle_id: 1 for card in commanders})
    by_id = {card.oracle_id: card for card in commanders}
    for card, quantity in main:
        counts[card.oracle_id] += quantity
        by_id[card.oracle_id] = card
    violations = []
    for oracle_id, count in counts.items():
        card = by_id[oracle_id]
        if card.is_basic or card.deck_limit == UNLIMITED:
            continue
        limit = card.deck_limit or 1
        if count > limit:
            allowed = "uma cópia" if limit == 1 else f"até {limit} cópias"
            violations.append(
                Violation(ViolationCode.SINGLETON, f"{count} cópias, aceita {allowed}", card.name)
            )
    return sorted(violations, key=lambda violation: violation.card or "")


def _check_legal(card: CardInfo, ruleset: Ruleset) -> list[Violation]:
    """R15 e papel (R5)."""
    violations = []
    legality = ruleset.banlist_overrides.get(card.name, card.commander_legality)
    if legality == "banned":
        violations.append(Violation(ViolationCode.BANNED, "banida no Commander", card.name))
    elif legality != "legal" or not card.is_deck_card:
        violations.append(Violation(ViolationCode.BANNED, "não é legal no Commander", card.name))
    if not card.paper_available:
        violations.append(Violation(ViolationCode.NOT_PAPER, "não existe em papel", card.name))
    return violations


def _check_companion(card: CardInfo, starting: list[CardInfo], ruleset: Ruleset) -> list[Violation]:
    """R16."""
    if "Companion" not in card.keywords:
        return [Violation(ViolationCode.COMPANION_INVALID, "não é companion", card.name)]
    if card.name in ruleset.refused_companions:
        return [
            Violation(
                ViolationCode.COMPANION_INVALID,
                "não pode ser companion no Commander (vale só como carta comum)",
                card.name,
            )
        ]
    entry = companion.CHECKS.get(card.name)
    if entry is None:
        return [
            Violation(
                ViolationCode.COMPANION_INVALID,
                "condição deste companion ainda não implementada",
                card.name,
            )
        ]
    check, rule = entry
    broken = sorted({failing.name for failing in check(starting)})
    if not broken:
        return []
    shown = ", ".join(broken[:10]) + (f" e mais {len(broken) - 10}" if len(broken) > 10 else "")
    return [
        Violation(ViolationCode.COMPANION_INVALID, f"exige {rule}; quebram: {shown}", card.name)
    ]
