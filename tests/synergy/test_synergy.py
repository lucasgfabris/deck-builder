import uuid

from deckbuilder.index.document import canonical_document, functional_document
from deckbuilder.index.search import fuse
from deckbuilder.synergy.combos import ComboInfo, parse_variant, two_card_combo_names
from deckbuilder.synergy.graph import Themes, pair_synergy, rarity, shared_themes
from tests.enrich.factories import ONTOLOGY, view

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


def test_rrf_joins_rankings_and_breaks_ties_by_id() -> None:
    hits = fuse([[A, B], [B, C]])
    assert [hit.oracle_id for hit in hits] == [B, *sorted([A, C], key=str)]


def test_documents() -> None:
    card = view("Destroy target creature.", "Instant", keywords={"Flash"})
    assert canonical_document(card, "Instant", "{1}{B}", 2.0) == (
        "Instant | {1}{B} | MV 2\nDestroy target creature.\nKeywords: Flash"
    )
    text = functional_document({("removal", "role"), ("tokens", "provides")}, ONTOLOGY)
    assert text is not None
    assert text.startswith("Função Remoção pontual:")
    assert "Habilita Fichas:" in text
    assert functional_document(set(), ONTOLOGY) is None
