from pathlib import Path

from deckbuilder.rules import brackets
from deckbuilder.rules.ruleset import load_ruleset
from tests.rules.factories import card

RULESET = load_ruleset(Path(__file__).resolve().parents[2] / "config" / "rulesets" / "2026-12.yaml")


def gc(name: str, category: str = "tutor") -> object:
    return card(name, game_changer=True, game_changer_category=category)


def messages(cards: list, bracket: int) -> list[str]:  # type: ignore[type-arg]
    report = brackets.analyze(cards, RULESET)
    return [violation.message for violation in brackets.check(report, RULESET, bracket)]


def test_four_game_changers_break_bracket_3_but_not_4() -> None:
    cards = [gc(f"Tutor {i}") for i in range(4)]
    assert messages(cards, 3) == [
        "4 Game Changers, o bracket 3 (Clash) aceita 3: Tutor 0, Tutor 1, Tutor 2, Tutor 3"
    ]
    assert messages(cards, 4) == []
    assert brackets.minimum_bracket(brackets.analyze(cards, RULESET), RULESET) == 4


def test_fast_mana_is_not_allowed_in_bracket_3() -> None:
    assert messages([gc("Ancient Tomb", "fastmana")], 3) == [
        "1 Game Changers de fast mana, o bracket 3 (Clash) aceita 0: Ancient Tomb"
    ]
    four_fast = [gc(f"Mox {i}", "fastmana") for i in range(4)]
    assert len(messages(four_fast, 4)) == 1
    assert messages(four_fast, 5) == []


def test_deck_without_game_changers_fits_bracket_1_and_2() -> None:
    cards = [card("Sol Ring"), card("Arcane Signet")]
    assert messages(cards, 2) == []
    assert brackets.minimum_bracket(brackets.analyze(cards, RULESET), RULESET) == 1


def test_extra_turns_and_mass_land_denial_with_ignore_lists() -> None:
    warp = card("Time Warp", "Sorcery", tags={"extra-turn"})
    stretch = card("Time Stretch", "Sorcery", tags={"extra-turn"})
    emrakul = card("Emrakul, the Promised End", "Creature", tags={"extra-turn"})
    armageddon = card("Armageddon", "Sorcery", tags={"mass-land-denial"})
    liliana = card("Liliana of the Veil", "Planeswalker", tags={"mass-land-denial"})

    report = brackets.analyze([warp, stretch, emrakul, armageddon, liliana], RULESET)
    assert report.extra_turns == ["Time Stretch", "Time Warp"]
    assert report.mass_land_denial == ["Armageddon"]
    assert report.two_card_combos is None
    assert brackets.minimum_bracket(report, RULESET) == 5
    assert (
        brackets.minimum_bracket(brackets.analyze([warp, emrakul, liliana], RULESET), RULESET) == 1
    )
