"""Mecânicas: quem dá ao time, à tribo, por equipamento, quem tem e quem só cita a palavra."""

import pytest

from deckbuilder.enrich.extractor import Tribes, classify_keyword, keyword_features
from deckbuilder.enrich.ontology import Strength
from tests.enrich.factories import ONTOLOGY, view

TRIBES = Tribes.build(["Vampire", "Elf", "Goblin"], ONTOLOGY.tribal.plurals)
NAMES = list(ONTOLOGY.keywords)


def kinds(text: str, keyword: str) -> list[str]:
    return [kind for kind, _, _ in classify_keyword(text, keyword, TRIBES, NAMES)]


@pytest.mark.parametrize(
    ("text", "keyword", "expected"),
    [
        ("Creatures you control have trample.", "Trample", ["team"]),
        ("Other Vampire creatures you control get +1/+1 and have trample.", "Trample",
         ["tribe:Vampire"]),
        ("Other Daleks you control have haste.", "Haste", ["tribe:Dalek"]),
        ("Creatures of the chosen type you control get +1/+1 and have trample.", "Trample",
         ["team"]),
        ("Equipped creature gets +2/+2 and has trample.\nEquip {2}", "Trample", ["equip"]),
        ("Flying, trample\nWhenever CARDNAME attacks, draw a card.", "Trample", ["has"]),
        ("As long as you control an artifact, CARDNAME has flying.", "Flying", ["has"]),
        ("As long as equipped creature is legendary, it has menace.", "Menace", ["equip"]),
        ("This creature enters with a lifelink counter on it.", "Lifelink", ["has"]),
        ("Put a flying counter on each creature you control.", "Flying", ["team"]),
        ("Target creature gets +3/+3 and gains trample until end of turn.", "Trample",
         ["temporary"]),
        ("When this Aura enters, enchanted creature gains hexproof until end of turn.",
         "Hexproof", ["temporary"]),
        ("Creatures you control with flying get +1/+1.", "Flying", ["payoff"]),
        ("Creatures you control with counters on them have haste.", "Haste", ["team"]),
        ("Creatures your opponents control lose flying.", "Flying", []),
        ("CARDNAME can't be blocked except by creatures with flying.", "Flying", []),
        ("Create a 1/1 white Spirit creature token with flying.", "Flying", []),
        ("Destroy target creature with flying.", "Flying", []),
        ('Enchanted creature has "{T}: Create a copy, except it has haste."', "Haste", []),
        ("As long as enchanted creature has vigilance, it assigns combat damage.", "Vigilance",
         []),
    ],
)  # fmt: skip
def test_classification(text: str, keyword: str, expected: list[str]) -> None:
    assert kinds(text, keyword) == expected


def test_features_and_markers() -> None:
    card = view("Vampire creatures you control have trample.\nFlying", "Enchantment")
    found = {
        (f.feature, f.relation, f.strength)
        for f in keyword_features(card, ONTOLOGY.keywords, TRIBES)
    }
    assert ("keyword:Trample", "provides", Strength.STRONG) in found
    assert ("grant:Trample:Vampire", "provides", Strength.STRONG) in found
    assert ("has:Flying", "provides", Strength.MEDIAN) in found

    temporary = view("Target creature gains trample until end of turn.", "Instant")
    weak = keyword_features(temporary, ONTOLOGY.keywords, TRIBES)
    assert [(f.feature, f.strength) for f in weak] == [("keyword:Trample", Strength.WEAK)]
