"""R17: Game Changers, fast mana, turnos extras e destruição em massa de terrenos.

Os combos de duas cartas vêm do Commander Spellbook; sem combos carregados, ficam como não
avaliados."""

from collections.abc import Iterable
from dataclasses import dataclass

from deckbuilder.rules.cards import CardInfo
from deckbuilder.rules.ruleset import Ruleset, TagRule
from deckbuilder.rules.violations import Violation, ViolationCode


@dataclass(frozen=True)
class BracketReport:
    game_changers: list[str]
    fast_mana: list[str]
    extra_turns: list[str]
    mass_land_denial: list[str]
    two_card_combos: list[str] | None = None  # None: não avaliado


def _matches(card: CardInfo, rule: TagRule) -> bool:
    return (
        rule.tag in card.tags
        and not card.types & rule.ignore_types
        and card.name not in rule.ignore
    )


def analyze(
    cards: Iterable[CardInfo], ruleset: Ruleset, two_card_combos: list[str] | None = None
) -> BracketReport:
    unique = sorted({card.oracle_id: card for card in cards}.values(), key=lambda card: card.name)
    return BracketReport(
        game_changers=[card.name for card in unique if card.game_changer],
        fast_mana=[
            card.name
            for card in unique
            if card.game_changer and card.game_changer_category == ruleset.fast_mana_category
        ],
        extra_turns=[card.name for card in unique if _matches(card, ruleset.extra_turns)],
        mass_land_denial=[card.name for card in unique if _matches(card, ruleset.mass_land_denial)],
        two_card_combos=two_card_combos,
    )


def _over(found: list[str], limit: int | None) -> bool:
    return limit is not None and len(found) > limit


def check(report: BracketReport, ruleset: Ruleset, bracket: int) -> list[Violation]:
    limits = ruleset.limits(bracket)
    label = f"bracket {bracket} ({limits.name})"
    violations: list[Violation] = []

    def add(found: list[str], limit: int | None, what: str) -> None:
        if _over(found, limit):
            violations.append(
                Violation(
                    ViolationCode.BRACKET,
                    f"{len(found)} {what}, o {label} aceita {limit}: {', '.join(found)}",
                )
            )

    add(report.game_changers, limits.game_changers, "Game Changers")
    add(report.fast_mana, limits.fast_mana_game_changers, "Game Changers de fast mana")
    add(report.extra_turns, limits.extra_turn_cards, "cartas de turno extra")
    if not limits.mass_land_denial:
        add(report.mass_land_denial, 0, "cartas de destruição em massa de terrenos")
    if not limits.two_card_combos and report.two_card_combos:
        add(report.two_card_combos, 0, "combos de duas cartas")
    return violations


def minimum_bracket(report: BracketReport, ruleset: Ruleset) -> int:
    """Menor bracket cujos limites o deck respeita."""
    for bracket in sorted(ruleset.brackets):
        if not check(report, ruleset, bracket):
            return bracket
    return max(ruleset.brackets)
