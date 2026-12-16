from deckbuilder.builder.intent import (
    NameBook,
    NameEntry,
    fold,
    parse_color_option,
    parse_colors,
    parse_idea,
)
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


def test_idea_by_description_and_without_known_terms() -> None:
    spec = parse_idea("cemitério cheio, trazer coisas de volta", ONTOLOGY, TRIBES, BOOK)
    assert [item.theme for item in spec.themes] == ["graveyard"]
    spec = parse_idea("quero algo bem esquisito", ONTOLOGY, TRIBES, BOOK)
    assert spec.themes == []
    assert spec.notes == [
        "Não reconhecido na ideia (ignorado): esquisito.",
        "Nenhum tema reconhecido na ideia; o deck se monta em volta do comandante.",
    ]


def test_fold_removes_accents() -> None:
    assert fold("Proteção ÉPICA") == "protecao epica"


def test_mechanics_and_generic_tribal() -> None:
    spec = parse_idea("deck de elfos com voadores e trample", ONTOLOGY, TRIBES, BOOK)
    assert [t.theme for t in spec.themes] == ["tribal:Elf", "keyword:Flying", "keyword:Trample"]
    spec = parse_idea("deck tribal com foco em aristocrats", ONTOLOGY, TRIBES, BOOK)
    assert [t.theme for t in spec.themes] == ["tribal:*", "aristocrats"]
    spec = parse_idea("tribal de zumbis", ONTOLOGY, TRIBES, BOOK)
    assert [t.theme for t in spec.themes] == ["tribal:Zombie"]
    spec = parse_idea("criaturas pequenas com tokens", ONTOLOGY, TRIBES, BOOK)
    assert [t.theme for t in spec.themes] == ["small_creatures", "tokens"]
    assert not spec.notes


def test_copying_creatures_is_clones_and_copying_spells_is_spellslinger() -> None:
    spec = parse_idea("tribal de zumbis com foco em copiar as criaturas", ONTOLOGY, TRIBES, BOOK)
    assert [t.theme for t in spec.themes] == ["tribal:Zombie", "clones"]
    assert not spec.notes
    spec = parse_idea("Izzet, copiar magicas", ONTOLOGY, TRIBES, BOOK)
    assert [t.theme for t in spec.themes] == ["spellslinger"]


def test_ignored_words_are_kept_and_an_empty_idea_is_not_understood() -> None:
    spec = parse("deck de patos")
    assert spec.ignored == ["patos"]  # type: ignore[attr-defined]
    assert not spec.understood()  # type: ignore[attr-defined]
    assert parse("elfos e patos").understood()  # type: ignore[attr-defined]
    assert parse("um deck em Mardu").understood()  # type: ignore[attr-defined]
