from deckbuilder.builder.intent import (
    FEW,
    NameBook,
    NameEntry,
    fold,
    parse_color_option,
    parse_colors,
    parse_idea,
    read_colors,
)
from deckbuilder.normalize.colors import COLOR_BITS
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


def test_card_type_limits_in_portuguese_and_english() -> None:
    for idea in (
        "deck sem criaturas",
        "comandante que não usa criaturas",
        "sem nenhuma criatura",
        "creatureless deck",
        "deck with no creatures",
    ):
        spec = parse(idea)
        assert spec.type_limits == {"Creature": 0}, idea  # type: ignore[attr-defined]
        assert spec.understood(), idea  # type: ignore[attr-defined]
        assert not spec.ignored, idea  # type: ignore[attr-defined]
    assert parse("elfos com poucas criaturas").type_limits == {"Creature": FEW}  # type: ignore[attr-defined]
    spec = parse("no máximo 5 criaturas e sem artefatos")
    assert spec.type_limits == {"Creature": 5, "Artifact": 0}  # type: ignore[attr-defined]
    assert spec.notes[0] == (  # type: ignore[attr-defined]
        "Tipos de carta: no máximo 5 criaturas, sem artefatos (o comandante não conta)."
    )
    assert parse("guerreiros com foco no artefato").type_limits == {}  # type: ignore[attr-defined]


def test_only_some_types_vetoes_the_others_and_keeps_the_theme() -> None:
    spec = parse("só feitiços e instantâneas")
    assert spec.type_limits == {  # type: ignore[attr-defined]
        kind: 0 for kind in ("Creature", "Artifact", "Enchantment", "Planeswalker", "Battle")
    }
    assert [t.theme for t in spec.themes] == ["spellslinger"]  # type: ignore[attr-defined]


def colors(idea: str) -> str:
    request = read_colors(idea, idea)
    if request.mask is None:
        return f"{request.count}/-{request.excluded}"
    return "".join(c for c in "WUBRG" if request.mask & COLOR_BITS[c]) or "C"


def test_every_named_color_combination() -> None:
    named = {
        "Azorius": "WU", "Dimir": "UB", "Rakdos": "BR", "Gruul": "RG", "Selesnya": "WG",
        "Orzhov": "WB", "Izzet": "UR", "Golgari": "BG", "Boros": "WR", "Simic": "UG",
        "Bant": "WUG", "Esper": "WUB", "Grixis": "UBR", "Jund": "BRG", "Naya": "WRG",
        "Abzan": "WBG", "Jeskai": "WUR", "Mardu": "WBR", "Sultai": "UBG", "Temur": "URG",
        "Yore": "WUBR", "Yore-Tiller": "WUBR", "Dune": "WBRG", "Witch": "WUBG", "Ink": "WURG",
        "Glint-Eye": "UBRG", "WUBRG": "WUBRG", "5c": "WUBRG", "rainbow": "WUBRG",
        "cinco cores": "WUBRG",
    }  # fmt: skip
    for idea, expected in named.items():
        assert colors(f"deck em {idea}") == expected, idea


def test_colors_by_abbreviation_count_and_the_color_left_out() -> None:
    assert colors("deck UR de mágicas") == "UR"
    assert colors("W/U/B") == "WUB"
    assert colors("sem verde") == "WUBR"  # o nome comum do deck de quatro cores
    assert colors("quatro cores sem branco") == "UBRG"
    assert colors("deck sem azul em Esper") == "WB"
    assert colors("without blue") == "WBRG"
    assert colors("quatro cores") == "4/-0"
    assert colors("duas cores sem azul") == "2/-2"
    assert colors("goblins sem azul nem verde") == "None/-18"
    assert colors("sem cor citada") == "None/-0"
    spec = parse("tribal de elfos em 3 cores")
    assert spec.color_count == 3 and spec.understood()  # type: ignore[attr-defined]
    assert not parse("deck sem verde").ignored  # type: ignore[attr-defined]
