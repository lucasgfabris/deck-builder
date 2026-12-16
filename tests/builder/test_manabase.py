from deckbuilder.builder.candidates import Candidate
from deckbuilder.builder.manabase import build_manabase, count_pips, land_count, split_basics
from tests.builder.factories import candidate

WU = 1 | 2


def spells(*costs: str) -> list[Candidate]:
    return [candidate(f"Spell {i}", mana_cost=cost) for i, cost in enumerate(costs)]


def test_pips_count_hybrid_as_half() -> None:
    pips = count_pips(spells("{W}{W}{U}", "{W/U}", "{2}{G/P}"))
    assert pips["W"] == 2.5 and pips["U"] == 1.5 and pips["G"] == 0.5


def test_basics_follow_pips_two_to_one() -> None:
    assert split_basics(spells("{W}{W}", "{W}{W}", "{U}{U}"), WU, 30) == {
        "Plains": 20,
        "Island": 10,
    }


def test_every_deck_color_gets_a_basic_and_colorless_gets_wastes() -> None:
    assert split_basics(spells("{W}{W}{W}"), WU, 10) == {"Plains": 9, "Island": 1}
    assert split_basics(spells("{3}"), 0, 12) == {"Wastes": 12}


def test_land_count_follows_curve() -> None:
    assert land_count([candidate("Cheap", cmc=2)] * 10) == 36
    assert land_count([candidate("Mid", cmc=3)] * 10) == 37
    assert land_count([candidate("Big", cmc=4)] * 10) == 38


def test_manabase_prefers_dual_lands_and_skips_wrong_fetches() -> None:
    dual = candidate("Dual", types=["Land"], identity=WU, produced=WU, popularity=0.2)
    mono = candidate("Mono", types=["Land"], identity=1, produced=1, popularity=0.9)
    wrong = candidate(
        "Wrong Fetch",
        types=["Land"],
        identity=0,
        popularity=1.0,
        text="Search your library for a Swamp or Mountain card, put it onto the battlefield.",
    )
    result = build_manabase(
        [mono, wrong, dual],
        spells("{W}{U}"),
        WU,
        total=4,
        theme_score=lambda _: 0.0,
        allowed=lambda *_: True,
    )
    assert [card.name for card in result.nonbasic] == ["Dual", "Mono"]
    assert sum(result.basics.values()) == 2
