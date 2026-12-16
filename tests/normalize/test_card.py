from datetime import UTC, datetime
from typing import Any

import pytest

from deckbuilder.normalize.card import CardRecord, normalize_card
from deckbuilder.normalize.scryfall_models import ScryfallCard
from tests.normalize.factories import face, scryfall_card

NOW = datetime(2026, 12, 15, tzinfo=UTC)


def normalize(raw: dict[str, Any]) -> CardRecord:
    return normalize_card(ScryfallCard.model_validate(raw), raw, NOW)


def test_single_face_card_becomes_face_zero() -> None:
    record = normalize(
        scryfall_card(
            "Llanowar Elves",
            oracle_text="{T}: Add {G}.",
            produced_mana=["G"],
            power="1",
            toughness="1",
        )
    )
    assert record.card["oracle_text_full"] == "{T}: Add {G}."
    assert record.card["produced_mana_mask"] == 16
    assert [f["name"] for f in record.faces] == ["Llanowar Elves"]
    assert record.faces[0]["power"] == "1"
    assert {(t["kind"], t["value"]) for t in record.types} == {("type", "Creature"), ("sub", "Elf")}


def test_modal_dfc_uses_front_face_and_joins_texts() -> None:
    raw = scryfall_card(
        "Valakut Awakening // Valakut Stoneforge",
        layout="modal_dfc",
        type_line="Instant // Land",
        mana_cost=None,
        oracle_text=None,
        colors=None,
        color_identity=["R"],
        card_faces=[
            face("Valakut Awakening", "Instant", "Draw cards.", mana_cost="{2}{R}", colors=["R"]),
            face("Valakut Stoneforge", "Land", "{T}: Add {R}.", colors=[]),
        ],
    )
    del raw["mana_cost"], raw["oracle_text"], raw["colors"]
    record = normalize(raw)
    assert record.card["oracle_text_full"] == "Draw cards.\n//\n{T}: Add {R}."
    assert record.card["mana_cost"] == "{2}{R} // "
    assert record.card["colors_mask"] == 8
    assert record.card["is_creature"] is False
    assert [f["type_line"] for f in record.faces] == ["Instant", "Land"]


def test_split_card_keeps_top_level_mana_cost() -> None:
    record = normalize(
        scryfall_card(
            "Fire // Ice",
            layout="split",
            type_line="Instant // Instant",
            mana_cost="{1}{R} // {1}{U}",
            colors=["U", "R"],
            card_faces=[
                face("Fire", "Instant", "Fire deals 2 damage.", mana_cost="{1}{R}"),
                face("Ice", "Instant", "Tap target permanent.", mana_cost="{1}{U}"),
            ],
        )
    )
    assert record.card["mana_cost"] == "{1}{R} // {1}{U}"
    assert len(record.faces) == 2


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"type_line": "Legendary Creature — Elf"}, True),
        ({"type_line": "Creature — Elf"}, False),
        ({"type_line": "Legendary Artifact — Vehicle", "power": "4", "toughness": "4"}, True),
        ({"type_line": "Legendary Artifact — Spacecraft", "power": "3", "toughness": "5"}, True),
        ({"type_line": "Legendary Artifact — Spacecraft"}, False),
        ({"type_line": "Legendary Artifact"}, False),
        (
            {
                "type_line": "Legendary Planeswalker — Grist",
                "oracle_text": "As long as Grist isn't on the battlefield, it's a 1/1 Insect "
                "creature in addition to its other types.",
            },
            True,
        ),
        (
            {
                "type_line": "Legendary Planeswalker — Teferi",
                "oracle_text": "Teferi, Temporal Archmage can be your commander.",
            },
            True,
        ),
        ({"type_line": "Legendary Enchantment — Background"}, False),
    ],
)
def test_can_be_commander(overrides: dict[str, Any], expected: bool) -> None:
    assert normalize(scryfall_card("X", **overrides)).card["can_be_commander"] is expected


def test_meld_result_and_stickers_are_not_deck_cards() -> None:
    meld = normalize(
        scryfall_card(
            "Brisela, Voice of Nightmares",
            layout="meld",
            type_line="Legendary Creature — Eldrazi Angel",
            all_parts=[
                {
                    "object": "related_card",
                    "name": "Bruna, the Fading Light",
                    "component": "meld_part",
                },
                {
                    "object": "related_card",
                    "name": "Brisela, Voice of Nightmares",
                    "component": "meld_result",
                },
            ],
        )
    )
    part = normalize(
        scryfall_card(
            "Bruna, the Fading Light",
            layout="meld",
            type_line="Legendary Creature — Angel Horror",
            all_parts=[
                {
                    "object": "related_card",
                    "name": "Brisela, Voice of Nightmares",
                    "component": "meld_result",
                },
            ],
        )
    )
    sticker = normalize(scryfall_card("Sassy Gremlin Blood", type_line="Stickers"))
    assert meld.card["is_deck_card"] is False
    assert meld.card["can_be_commander"] is False
    assert part.card["is_deck_card"] is True
    assert part.card["can_be_commander"] is True
    assert sticker.card["is_deck_card"] is False


def test_reversible_card_takes_oracle_id_from_face() -> None:
    raw = scryfall_card(
        "Zndrsplt // Zndrsplt",
        layout="reversible_card",
        card_faces=[
            face(
                "Zndrsplt",
                "Legendary Creature — Homunculus",
                oracle_id="11111111-1111-1111-1111-111111111111",
            ),
            face(
                "Zndrsplt",
                "Legendary Creature — Homunculus",
                oracle_id="11111111-1111-1111-1111-111111111111",
            ),
        ],
    )
    del raw["oracle_id"]
    assert str(normalize(raw).card["oracle_id"]) == "11111111-1111-1111-1111-111111111111"


def test_content_hash_ignores_legality_and_price_but_not_text() -> None:
    base = scryfall_card("X", oracle_text="Flying")
    same = dict(base, legalities={"commander": "banned"}, prices={"usd": "99"}, edhrec_rank=1)
    changed = dict(base, oracle_text="Flying, haste")
    assert normalize(base).card["content_hash"] == normalize(same).card["content_hash"]
    assert normalize(base).card["content_hash"] != normalize(changed).card["content_hash"]


def test_legality_game_changer_and_deck_limit() -> None:
    record = normalize(
        scryfall_card(
            "Relentless Rats",
            oracle_text="A deck can have any number of cards named Relentless Rats.",
            legalities={"commander": "legal"},
            game_changer=True,
            game_changer_category="tutor",
        )
    )
    assert record.card["deck_limit"] == -1
    assert record.card["game_changer"] is True
    assert record.card["game_changer_category"] == "tutor"
