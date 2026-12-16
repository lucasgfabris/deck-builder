import uuid
from collections.abc import Sequence
from pathlib import Path

from deckbuilder.builder.archetype import Weights, load_archetypes
from deckbuilder.builder.candidates import Candidate
from deckbuilder.rules.cards import CardInfo
from deckbuilder.rules.ruleset import load_ruleset
from deckbuilder.synergy.graph import Themes

ROOT = Path(__file__).resolve().parents[2]
RULESET = load_ruleset(ROOT / "config" / "rulesets" / "2026-12.yaml")
ARCHETYPES = load_archetypes(ROOT / "config" / "archetypes")
WEIGHTS: Weights = ARCHETYPES["default"].weights  # type: ignore[assignment]


def candidate(
    name: str,
    *,
    cmc: float = 2,
    types: Sequence[str] = ("Creature",),
    mana_cost: str = "{1}{R}",
    roles: Sequence[str] = (),
    provides: Sequence[str] = (),
    consumes: Sequence[str] = (),
    popularity: float = 0.5,
    identity: int = 8,
    produced: int = 0,
    text: str = "",
    game_changer: bool = False,
    commander: bool = False,
    basic: bool = False,
) -> Candidate:
    oracle_id = uuid.uuid5(uuid.NAMESPACE_DNS, name)
    return Candidate(
        card=CardInfo(
            oracle_id=oracle_id,
            name=name,
            mana_cost=mana_cost,
            cmc=cmc,
            oracle_text=text,
            color_identity_mask=identity,
            types=frozenset(types),
            game_changer=game_changer,
            can_be_commander=commander,
            is_basic=basic,
        ),
        front_name=name.split(" // ")[0],
        produced_mana_mask=produced,
        popularity=popularity,
        roles=frozenset(roles),
        themes=Themes(frozenset(provides), frozenset(consumes)),
    )
