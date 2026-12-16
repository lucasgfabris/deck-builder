import uuid

from deckbuilder.synergy.combos import ComboInfo, parse_variant, two_card_combo_names
from deckbuilder.synergy.graph import Themes, pair_synergy, rarity, shared_themes

A, B, C = (uuid.uuid5(uuid.NAMESPACE_DNS, name) for name in "abc")


def variant(**extra: object) -> dict[str, object]:
    return {
        "id": "1-2",
        "status": "OK",
        "requires": [],
        "legalities": {"commander": True},
        "uses": [{"card": {"oracleId": str(A)}, "quantity": 1}, {"card": {"oracleId": str(B)}}],
        "produces": [{"feature": {"name": "Infinite mana"}}],
        **extra,
    }


def test_parse_variant_keeps_only_named_legal_combos() -> None:
    parsed = parse_variant(variant())
    assert parsed is not None
    row, cards = parsed
    assert row == {"id": "1-2", "card_count": 2, "produces": ["Infinite mana"], "popularity": None}
    assert cards == {A: 1, B: 1}
    assert parse_variant(variant(requires=[{"template": {"name": "Any sac outlet"}}])) is None
    assert parse_variant(variant(legalities={"commander": False})) is None
    assert parse_variant(variant(status="E")) is None


def test_two_card_combo_names_are_sorted_pairs() -> None:
    combos = [ComboInfo("x", frozenset({A, B})), ComboInfo("y", frozenset({A, B, C}))]
    assert two_card_combo_names(combos, {A: "Zealot", B: "Altar", C: "Other"}) == ["Altar + Zealot"]


def test_synergy_is_provides_against_consumes_and_rare_themes_weigh_more() -> None:
    maker = Themes(provides=frozenset({"tokens", "spellslinger"}))
    payoff = Themes(consumes=frozenset({"tokens"}))
    assert shared_themes(maker, payoff) == {"tokens"}
    weights = rarity([maker, payoff, *[Themes(provides=frozenset({"spellslinger"}))] * 20])
    assert weights["tokens"] > weights["spellslinger"]
    assert pair_synergy(maker, payoff, weights) == weights["tokens"]
