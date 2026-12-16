import pytest

from deckbuilder.rules.decklist import DeckLine, DecklistError, parse_decklist


def test_parses_crlf_list_with_blank_lines_between_groups() -> None:
    text = "1 Worf, Defiant Commander\r\n\r\n1 Sol Ring\r\n5 Mountain\r\n"
    assert parse_decklist(text) == [
        DeckLine(1, "Worf, Defiant Commander", 1),
        DeckLine(1, "Sol Ring", 3),
        DeckLine(5, "Mountain", 4),
    ]


def test_ignores_comment_and_header_lines_but_keeps_split_names() -> None:
    text = "﻿// Comandante\n# nota\n1 Fire // Ice\n"
    assert parse_decklist(text) == [DeckLine(1, "Fire // Ice", 3)]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Sol Ring", (1, "Sol Ring")),
        ("2x Optar", (2, "Optar")),
        ("2 Optar (DOM) 60", (2, "Optar")),
        ("3 Optar [DOM]", (3, "Optar")),
        ("4 [DOM] Optar", (4, "Optar")),
        ("1 Brazen Borrower", (1, "Brazen Borrower")),
    ],
)
def test_accepts_ligamagic_variants(line: str, expected: tuple[int, str]) -> None:
    (parsed,) = parse_decklist(line)
    assert (parsed.quantity, parsed.name) == expected


def test_rejects_zero_quantity() -> None:
    with pytest.raises(DecklistError, match="linha 2"):
        parse_decklist("1 Sol Ring\n0 Plains")
