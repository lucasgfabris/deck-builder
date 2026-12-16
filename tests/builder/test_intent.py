from deckbuilder.builder.intent import (
    NameBook,
    NameEntry,
    fold,
    parse_color_option,
    parse_colors,
    parse_idea,
)
from deckbuilder.builder.spec import ThemeWeight
from tests.builder.factories import FakeEmbedder
from tests.enrich.factories import ONTOLOGY

TRIBES = ["Warrior", "Elf", "Zombie"]
BOOK = NameBook(
    [
        (NameEntry("Worf, Defiant Commander", True, True, 900), None),
        (NameEntry("Sol Ring", False, False, 1), None),
        (NameEntry("Craterhoof Behemoth", False, False, 50), None),
        (NameEntry("Lathril, Blade of the Elves", True, True, 40), None),
    ]
)


def parse(idea: str) -> object:
    return parse_idea(idea, ONTOLOGY, TRIBES, BOOK)


def test_colors_from_guilds_shards_and_words() -> None:
    assert parse_colors("um deck em Mardu") == 1 | 4 | 8
    assert parse_colors("preto e verde") == 4 | 16
    assert parse_colors("deck incolor de artefatos") == 0
    assert parse_colors("sem cor citada") is None
    assert parse_color_option("wub") == 1 | 2 | 4
    assert parse_color_option("C") == 0


def test_portuguese_idea_with_commander_cards_bracket_and_negation() -> None:
    spec = parse_idea(
        'Comandante Worf, guerreiros atacando, com proteção, bracket 2, quero "Sol Ring" e '
        "sem Craterhoof Behemoth",
        ONTOLOGY,
        TRIBES,
        BOOK,
    )
    assert spec.commanders == ["Worf, Defiant Commander"]
    assert spec.include == ["Sol Ring"]
    assert spec.exclude == ["Craterhoof Behemoth"]
    assert spec.bracket == 2
    assert [item.theme for item in spec.themes] == ["tribal:Warrior", "combat"]
    assert spec.roles == ["protection"]


def test_full_legendary_name_becomes_commander_and_negated_theme_is_noted() -> None:
    spec = parse_idea("Lathril, Blade of the Elves, elfos, sem board wipe", ONTOLOGY, TRIBES, BOOK)
    assert spec.commanders == ["Lathril, Blade of the Elves"]
    assert [item.theme for item in spec.themes] == ["tribal:Elf"]
    assert spec.notes == ["Pedido para evitar: role:board_wipe."]


def test_idea_without_known_terms_falls_back_to_nearest_themes() -> None:
    spec = parse_idea("cemitério cheio, trazer coisas de volta", ONTOLOGY, TRIBES, BOOK)
    assert [item.theme for item in spec.themes] == ["graveyard"]
    spec = parse_idea("quero algo bem esquisito", ONTOLOGY, TRIBES, BOOK, FakeEmbedder())
    assert len(spec.themes) == 2
    assert all(isinstance(item, ThemeWeight) and item.weight < 1 for item in spec.themes)
    assert spec.notes[0].startswith("Nenhum tema citado pelo nome")


def test_fold_removes_accents() -> None:
    assert fold("Proteção ÉPICA") == "protecao epica"
