from pathlib import Path

from deckbuilder.export.grouping import DeckEntry, grouped
from deckbuilder.export.ligamagic import render, write


def entry(name: str, *types: str, cmc: float = 2, **extra: object) -> DeckEntry:
    layout = str(extra.pop("layout", "normal"))
    front = str(extra.pop("front", name))
    return DeckEntry(name, front, layout, frozenset(types), cmc, **extra)  # type: ignore[arg-type]


def worf_like_deck() -> list[DeckEntry]:
    return [
        entry("Worf, Defiant Commander", "Creature", cmc=3, is_commander=True),
        *(entry(f"Creature {i}", "Creature", cmc=i % 5) for i in range(30)),
        *(entry(f"Spell {i}", "Instant" if i % 2 else "Sorcery") for i in range(12)),
        *(entry(f"Rock {i}", "Artifact") for i in range(14)),
        *(entry(f"Aura {i}", "Enchantment") for i in range(6)),
        *(entry(f"Land {i}", "Land", cmc=0) for i in range(30)),
        entry("Mountain", "Land", cmc=0, quantity=7, is_basic=True),
    ]


def test_groups_match_the_ligamagic_screen() -> None:
    counts = {
        group: sum(item.quantity for item in items)
        for group, items in grouped(worf_like_deck()).items()
    }
    assert counts == {
        "Comandante": 1,
        "Criaturas": 30,
        "Mágicas": 12,
        "Artefatos": 14,
        "Encantamentos": 6,
        "Terrenos": 37,
    }


def test_type_precedence() -> None:
    cases = {
        "Artifact Creature": ({"Artifact", "Creature"}, "Criaturas"),
        "Dryad Arbor": ({"Land", "Creature"}, "Criaturas"),
        "Artifact Land": ({"Artifact", "Land"}, "Terrenos"),
        "Kindred Instant": ({"Kindred", "Instant"}, "Mágicas"),
        "Enchantment Artifact": ({"Enchantment", "Artifact"}, "Artefatos"),
    }
    entries = [entry(name, *types) for name, (types, _) in cases.items()]
    found = {item.name: group for group, items in grouped(entries).items() for item in items}
    assert found == {name: group for name, (_, group) in cases.items()}


def test_render_has_no_headers_blank_line_between_groups_and_basics_last(tmp_path: Path) -> None:
    deck = [
        entry("Boss", "Creature", is_commander=True),
        entry("Fire // Ice", "Instant", layout="split"),
        entry("Valakut Awakening // Valakut Stoneforge", "Instant", cmc=3,
              layout="modal_dfc", front="Valakut Awakening"),
        entry("Mountain", "Land", cmc=0, quantity=5, is_basic=True),
        entry("Ancient Tomb", "Land", cmc=0),
    ]  # fmt: skip
    text = render(deck)
    assert text == (
        "1 Boss\r\n\r\n1 Fire // Ice\r\n1 Valakut Awakening\r\n\r\n1 Ancient Tomb\r\n5 Mountain\r\n"
    )
    assert not any(line.startswith("//") for line in text.splitlines())
    write(deck, tmp_path / "out" / "deck.txt")
    assert (tmp_path / "out" / "deck.txt").read_bytes() == text.encode("utf-8")
