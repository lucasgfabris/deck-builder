from deckbuilder.builder.candidates import Candidate
from deckbuilder.builder.selector import MAX_HIGH_MV, Context, Selector
from deckbuilder.synergy.combos import ComboInfo
from deckbuilder.synergy.graph import rarity
from tests.builder.factories import RULESET, WEIGHTS, candidate

QUOTAS = {"ramp": 3, "removal": 2}


def pool() -> list[Candidate]:
    cards = [
        candidate(f"Goblin {i}", provides=["tribal:Goblin"], cmc=1 + i % 4, popularity=0.3)
        for i in range(30)
    ]
    cards += [
        candidate(f"Rock {i}", roles=["ramp"], types=["Artifact"], popularity=0.9) for i in range(4)
    ]
    cards += [candidate(f"Bolt {i}", roles=["removal"], types=["Instant"]) for i in range(3)]
    cards += [candidate(f"Fatty {i}", cmc=7, popularity=1.0) for i in range(12)]
    cards += [candidate("Elf Lord", consumes=["tribal:Elf"], popularity=1.0)]
    return cards


def selector(themes: dict[str, float] | None = None, bracket: int = 3, **extra: object) -> Selector:
    cards = pool()
    context = Context(
        commanders=[candidate("Boss", consumes=["tribal:Goblin"], commander=True)],
        themes=themes if themes is not None else {"tribal:Goblin": 1.0},
        quotas=QUOTAS,
        weights=WEIGHTS,
        ruleset=RULESET,
        bracket=bracket,
        rarity=rarity(card.themes for card in cards),
        **extra,  # type: ignore[arg-type]
    )
    return Selector(context)


def test_same_input_same_deck() -> None:
    first = selector().select(pool(), 25)
    second = selector().select(list(reversed(pool())), 25)
    assert [card.name for card in first.cards] == [card.name for card in second.cards]


def test_quotas_are_met_and_theme_fills_the_rest() -> None:
    selection = selector().select(pool(), 25)
    names = {card.name for card in selection.cards}
    assert selection.role_counts["ramp"] >= 3 and selection.role_counts["removal"] >= 2
    assert not selection.warnings
    assert sum(name.startswith("Goblin") for name in names) >= 15
    assert "Elf Lord" not in names  # lorde de outra tribo fica fora


def test_include_is_kept_and_curve_limits_big_spells() -> None:
    forced = candidate("Pet Card", popularity=0.0)
    selection = selector(themes={}).select([*pool(), forced], 40, include=[forced])
    assert "Pet Card" in {card.name for card in selection.cards}
    assert sum(card.card.cmc >= 6 for card in selection.cards) <= MAX_HIGH_MV


def test_quota_shortfall_becomes_a_warning() -> None:
    cards = [card for card in pool() if not card.name.startswith("Bolt")]
    selection = selector().select(cards, 25)
    assert selection.warnings == ["Cota de removal não fechada: 0 de 2."]


def test_bracket_limits_game_changers_and_two_card_combos() -> None:
    goblin = {"provides": ["tribal:Goblin"], "popularity": 1.0}
    changers = [candidate(f"Changer {i}", game_changer=True, **goblin) for i in range(5)]  # type: ignore[arg-type]
    combo = [candidate(f"Combo {side}", **goblin) for side in "AB"]  # type: ignore[arg-type]
    combos = [ComboInfo("c1", frozenset(card.oracle_id for card in combo))]
    cards = [*pool(), *changers, *combo]

    low = selector(bracket=3, combos=combos).select(cards, 30)
    names = {card.name for card in low.cards}
    assert sum(name.startswith("Changer") for name in names) == 3
    assert not {"Combo A", "Combo B"} <= names

    high = selector(bracket=5, combos=combos).select(cards, 30)
    assert {f"Changer {i}" for i in range(5)} | {"Combo A", "Combo B"} <= {
        card.name for card in high.cards
    }


def test_theme_targets_prefer_sources_that_reach_the_tribe() -> None:
    from deckbuilder.builder.requests import build_requests

    requests = build_requests(
        ["tribal:Goblin", "keyword:Trample"],
        {"tribal": 10, "keyword": 4, "keyword_sources": 2, "theme": 5},
    )
    extra = [
        candidate(
            "Anthem A",
            types=["Enchantment"],
            provides=["keyword:Trample", "grant:Trample:team"],
            popularity=0.1,
        ),
        candidate(
            "Anthem B",
            types=["Enchantment"],
            provides=["keyword:Trample", "grant:Trample:team"],
            popularity=0.1,
        ),
        candidate(
            "Trampling Goblin",
            provides=["tribal:Goblin", "has:Trample", "keyword:Trample"],
            popularity=0.1,
        ),
        candidate(
            "Trampling Elf",
            provides=["tribal:Elf", "has:Trample", "keyword:Trample"],
            popularity=1.0,
        ),
    ]
    cards = [*pool(), *extra]
    chosen = selector(
        themes={"tribal:Goblin": 1.0, "keyword:Trample": 1.0}, requests=requests
    ).select(cards, 25)
    names = {card.name for card in chosen.cards}
    assert {"Anthem A", "Anthem B", "Trampling Goblin"} <= names
    assert "Trampling Elf" not in names  # tem trample, mas não é goblin
    assert chosen.served["keyword:Trample#fontes"] == 2


def test_type_limits_cap_the_cards_of_that_type() -> None:
    selection = selector(type_limits={"Creature": 4}).select(pool(), 25)
    assert sum("Creature" in card.card.types for card in selection.cards) == 4
