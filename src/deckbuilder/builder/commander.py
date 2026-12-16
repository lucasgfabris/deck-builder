"""R21: sem comandante no pedido, escolhe o que mais combina com os temas e as cores."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from deckbuilder.builder.candidates import Candidate

ALTERNATIVES = 3


@dataclass(frozen=True)
class CommanderChoice:
    chosen: Candidate
    score: float
    alternatives: list[tuple[Candidate, float]]


def commander_score(card: Candidate, themes: Mapping[str, float]) -> float:
    """Tema que o comandante consome pesa mais: é ele que pede o deck em volta."""
    fit = sum(
        weight * (1.0 * (theme in card.themes.consumes) + 0.5 * (theme in card.themes.provides))
        for theme, weight in themes.items()
    )
    return 3.0 * fit + 1.5 * card.popularity


def choose_commander(
    pool: Sequence[Candidate], themes: Mapping[str, float], identity: int | None
) -> CommanderChoice | None:
    """Com cores pedidas, só comandantes com exatamente essa identidade (se houver algum)."""
    eligible = [card for card in pool if card.card.can_be_commander]
    if identity is not None:
        exact = [card for card in eligible if card.card.color_identity_mask == identity]
        eligible = exact or eligible
    ranked = sorted(
        ((commander_score(card, themes), card) for card in eligible),
        key=lambda item: (-item[0], item[1].name, str(item[1].oracle_id)),
    )
    if not ranked:
        return None
    (score, chosen), *rest = ranked
    return CommanderChoice(chosen, score, [(card, value) for value, card in rest[:ALTERNATIVES]])
