import pytest

from deckbuilder.normalize.colors import fits_identity, from_mask, to_mask
from deckbuilder.normalize.deck_limit import UNLIMITED, deck_limit
from deckbuilder.normalize.partner import Partner, PartnerKind, detect_partner
from deckbuilder.normalize.type_line import TypeLine, parse_type_line


def test_color_mask_round_trip() -> None:
    assert to_mask(["W", "B", "R"]) == 1 | 4 | 8
    assert from_mask(to_mask(["G", "W", "C"])) == ["W", "G", "C"]
    assert to_mask(None) == 0


@pytest.mark.parametrize(
    ("card", "commander", "fits"),
    [
        (["R"], ["R", "W", "B"], True),
        ([], ["R"], True),
        (["G"], ["R", "W", "B"], False),
        (["U", "G"], ["U"], False),
    ],
)
def test_fits_identity(card: list[str], commander: list[str], fits: bool) -> None:
    assert fits_identity(to_mask(card), to_mask(commander)) is fits


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (
            "Legendary Creature — Elf Druid",
            TypeLine(("Legendary",), ("Creature",), ("Elf", "Druid")),
        ),
        ("Basic Snow Land — Forest", TypeLine(("Basic", "Snow"), ("Land",), ("Forest",))),
        ("Kindred Instant — Goblin", TypeLine((), ("Kindred", "Instant"), ("Goblin",))),
        (
            "Legendary Creature — Time Lord Doctor",
            TypeLine(("Legendary",), ("Creature",), ("Time Lord", "Doctor")),
        ),
        ("Sorcery", TypeLine((), ("Sorcery",), ())),
    ],
)
def test_parse_type_line(line: str, expected: TypeLine) -> None:
    assert parse_type_line(line) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Flying", None),
        ("A deck can have any number of cards named Relentless Rats.", UNLIMITED),
        ("A deck can have any number of cards named Shadowborn Apostle.", UNLIMITED),
        ("A deck can have up to seven cards named Seven Dwarves.", 7),
        ("A deck can have up to nine cards named Nazgûl.", 9),
    ],
)
def test_deck_limit(text: str, expected: int | None) -> None:
    assert deck_limit(text) == expected


LEGENDARY_CREATURE = parse_type_line("Legendary Creature — Human")


@pytest.mark.parametrize(
    ("text", "type_line", "expected"),
    [
        ("Partner (You can have two commanders...)", None, Partner(PartnerKind.PARTNER)),
        (
            "Partner with Krav, the Unredeemed (When this creature enters...)",
            None,
            Partner(PartnerKind.PARTNER_WITH, "Krav, the Unredeemed"),
        ),
        (
            "Partner—Friends forever (You can have two commanders...)",
            None,
            Partner(PartnerKind.PARTNER_GROUP, "Friends forever"),
        ),
        (
            "Partner—Father & son",
            None,
            Partner(PartnerKind.PARTNER_GROUP, "Father & son"),
        ),
        (
            "Friends forever (You can have two...)",
            None,
            Partner(PartnerKind.PARTNER_GROUP, "Friends forever"),
        ),
        ("Choose a Background (You can have...)", None, Partner(PartnerKind.CHOOSE_BACKGROUND)),
        ("Doctor's companion (You can have...)", None, Partner(PartnerKind.DOCTORS_COMPANION)),
        (
            "Commander creatures you own have menace.",
            "Legendary Enchantment — Background",
            Partner(PartnerKind.BACKGROUND),
        ),
        ("Flying", "Legendary Creature — Time Lord Doctor", Partner(PartnerKind.DOCTOR)),
        ("Whenever a creature with partner enters, draw.", None, Partner()),
    ],
)
def test_detect_partner(text: str, type_line: str | None, expected: Partner) -> None:
    front = parse_type_line(type_line) if type_line else LEGENDARY_CREATURE
    assert detect_partner(text, front) == expected
