"""Vocabulário: cada estratégia comum de Commander é reconhecida em português e em inglês.

Uma frase por idioma, do jeito que alguém pediria. Se uma estratégia nova entrar na ontologia
sem frase aqui, `test_every_theme_and_keyword_has_phrases` falha.
"""

import pytest

from deckbuilder.builder.intent import (
    fold,
    match_tags,
    parse_idea,
    vocabulary_terms,
    with_verb_forms,
)
from deckbuilder.enrich.ontology import KEYWORD
from tests.builder.test_intent import BOOK
from tests.enrich.factories import ONTOLOGY

TRIBES = sorted({"Goblin", *ONTOLOGY.tribal.aliases})  # todas as tribos com nome em português

# tema → (frase em português, frase em inglês)
PHRASES: dict[str, tuple[str, str]] = {
    "tokens": ("deck de fichas", "tokens deck"),
    "go_wide": ("quero um exército de criaturas", "go wide deck"),
    "aristocrats": ("sacrificar criaturas", "aristocrats deck"),
    "counters": ("marcadores +1/+1 nas criaturas", "+1/+1 counters"),
    "blink": ("piscar criaturas com efeitos de entrada", "blink deck"),
    "clones": ("copiar criaturas", "copy creatures"),
    "landfall": ("terrenos entrando no campo", "landfall deck"),
    "lands": ("terrenos importam", "lands matter"),
    "spellslinger": ("muitas mágicas instantâneas e feitiços", "spellslinger with instants"),
    "graveyard": ("usar o cemitério", "graveyard deck"),
    "reanimator": ("reanimar criaturas", "reanimator deck"),
    "lifegain": ("ganhar vida", "lifegain deck"),
    "artifacts": ("deck de artefatos", "artifacts deck"),
    "enchantments": ("deck de encantamentos", "enchantress deck"),
    "equipment": ("equipamentos nas criaturas", "equipment deck"),
    "auras": ("criaturas com auras", "auras deck"),
    "voltron": ("dano de comandante", "voltron deck"),
    "combat": ("deck agressivo", "aggro deck"),
    "extra_combat": ("combates extras", "extra combat"),
    "treasure": ("fazer tesouros", "treasure deck"),
    "draw_matters": ("comprar cartas importa", "draw matters"),
    "discard": ("fazer o oponente descartar", "discard deck"),
    "mill": ("moer os oponentes", "mill deck"),
    "drain": ("drenar os oponentes", "drain deck"),
    "planeswalkers": ("deck de planeswalkers", "superfriends"),
    "vehicles": ("deck de veículos", "vehicles deck"),
    "legends": ("deck de lendárias", "legends deck"),
    "poison": ("veneno", "infect deck"),
    "small_creatures": ("criaturas pequenas", "small creatures"),
    "theft": ("roubar criaturas dos oponentes", "steal creatures"),
    "stax": ("travar a mesa", "stax deck"),
    "pillowfort": ("não ser atacado", "pillow fort"),
    "goad": ("provocar os oponentes", "goad deck"),
    "group_hug": ("ajudar todos na mesa", "group hug"),
    "storm": ("deck de tempestade", "storm deck"),
    "cascade": ("cascata", "cascade deck"),
    "wheels": ("girar a mão", "wheels deck"),
    "extra_turns": ("turnos extras", "extra turns"),
    "burn": ("dano direto nos oponentes", "burn deck"),
    "x_spells": ("mágicas de custo X", "x spells"),
    "energy": ("energia", "energy deck"),
    "ninjutsu": ("criaturas não bloqueadas", "ninjutsu deck"),
    "mutate": ("mutação", "mutate deck"),
    "face_down": ("criaturas viradas para baixo", "morph deck"),
    "cycling": ("reciclagem", "cycling deck"),
    "flashback": ("conjurar do cemitério", "flashback deck"),
    "madness": ("loucura", "madness deck"),
    "sagas": ("deck de sagas", "sagas deck"),
    "snow": ("permanentes de neve", "snow deck"),
    "devotion": ("devoção", "devotion deck"),
    "monarch": ("ser o monarca", "monarch deck"),
    "food": ("fichas de comida", "food deck"),
    "clues": ("investigar pistas", "clues deck"),
    "blood": ("fichas de sangue", "blood tokens"),
    "big_creatures": ("criaturas grandes", "big creatures"),
    "defenders": ("defensores", "defender deck"),
    "minus_counters": ("marcadores -1/-1", "wither deck"),
    "proliferate": ("proliferar", "proliferate deck"),
    "impulse": ("exilar do topo e jogar", "impulse draw"),
    "land_destruction": ("destruir terrenos", "land destruction"),
    "kicker": ("reforço", "kicker deck"),
    "chaos": ("caos com moedas e dados", "chaos deck"),
    "curses": ("maldições", "curses deck"),
}

# mecânica → (frase em português, frase em inglês)
KEYWORD_PHRASES: dict[str, tuple[str, str]] = {
    "Flying": ("criaturas voadoras", "flying creatures"),
    "Trample": ("criaturas com atropelar", "trample"),
    "Lifelink": ("vínculo com a vida", "lifelink"),
    "Deathtouch": ("toque mortífero", "deathtouch"),
    "Haste": ("criaturas com ímpeto", "haste"),
    "Menace": ("ameaça", "menace"),
    "Vigilance": ("vigilância", "vigilance"),
    "First strike": ("golpe primeiro", "first strike"),
    "Double strike": ("golpe duplo", "double strike"),
    "Reach": ("alcance", "reach"),
    "Hexproof": ("resistência a magia", "hexproof"),
    "Indestructible": ("criaturas indestrutíveis", "indestructible"),
    "Ward": ("proteção ward", "ward"),
    "Flash": ("lampejo", "flash"),
}

CASES = [
    pytest.param(f"{prefix}{name}", phrase, id=f"{prefix}{name}-{lang}")
    for table, prefix in ((PHRASES, ""), (KEYWORD_PHRASES, KEYWORD))
    for name, (pt, en) in table.items()
    for lang, phrase in (("pt", pt), ("en", en))
]


def themes_of(idea: str) -> list[str]:
    return [item.theme for item in parse_idea(idea, ONTOLOGY, TRIBES, BOOK).themes]


def test_every_theme_and_keyword_has_phrases() -> None:
    assert set(PHRASES) == set(ONTOLOGY.themes)
    assert set(KEYWORD_PHRASES) == set(ONTOLOGY.keywords)


@pytest.mark.parametrize(("theme", "phrase"), CASES)
def test_phrase_is_recognized(theme: str, phrase: str) -> None:
    assert theme in themes_of(phrase)


@pytest.mark.parametrize(("theme", "phrase"), CASES)
def test_phrase_with_a_tribe_keeps_both(theme: str, phrase: str) -> None:
    found = themes_of(f"vampiros, {phrase}")
    assert "tribal:Vampire" in found
    assert theme in found


TRIBE_CASES = [
    pytest.param(tribe, term, id=f"{tribe}-{term}")
    for tribe, terms in ONTOLOGY.tribal.aliases.items()
    for term in terms
]


@pytest.mark.parametrize(("tribe", "term"), TRIBE_CASES)
def test_every_portuguese_tribe_name_is_recognized(tribe: str, term: str) -> None:
    assert f"tribal:{tribe}" in themes_of(f"deck de {term}")


def test_bears_in_portuguese() -> None:
    assert themes_of("deck de ursos") == ["tribal:Bear"]


def test_no_term_belongs_to_two_sources() -> None:
    """Um termo é de uma fonte só: função, tribo, mecânica ou tema."""
    owners: dict[str, set[str]] = {}

    def own(term: str, owner: str) -> None:
        owners.setdefault(fold(term), set()).add(owner)

    for name, role in ONTOLOGY.roles.items():
        for term in (name.replace("_", " "), role.label, *role.aliases):
            own(term, f"role:{name}")
    for tribe in TRIBES:
        plural = ONTOLOGY.tribal.plurals.get(tribe, f"{tribe}s")
        for term in (tribe, plural, *ONTOLOGY.tribal.aliases.get(tribe, ())):
            own(term, f"tribal:{tribe}")
    for name, aliases in ONTOLOGY.keywords.items():
        for term in (name, *aliases):
            own(term, f"{KEYWORD}{name}")
    for name, theme in ONTOLOGY.themes.items():
        for term in (name.replace("_", " "), theme.label, *theme.aliases):
            own(term, name)
    clashes = {term: owner for term, owner in owners.items() if len(owner) > 1}
    assert clashes == {}
    assert set(vocabulary_terms(ONTOLOGY, TRIBES)) <= set(owners) | {"tribal", "tribo", "tribais"}


TAG_TERMS = {"sacrifice outlet": "sacrifice-outlet", "enrage": "enrage", "outlet": "outlet"}


def test_tag_terms_prefer_word_pairs() -> None:
    words = ["sacrifice", "outlet", "and", "enrage"]
    assert match_tags(words, TAG_TERMS) == [
        ("sacrifice outlet", "sacrifice-outlet"),
        ("enrage", "enrage"),
    ]


def test_unknown_english_word_falls_back_to_an_oracle_tag() -> None:
    spec = parse_idea("dinosaurs with enrage", ONTOLOGY, ["Dinosaur"], BOOK, tag_terms=TAG_TERMS)
    assert [item.theme for item in spec.themes] == ["tribal:Dinosaur", "tag:enrage"]
    assert any("tag do Scryfall enrage" in note for note in spec.notes)


def test_tag_fallback_does_not_shadow_the_ontology() -> None:
    spec = parse_idea("aristocrats deck", ONTOLOGY, TRIBES, BOOK, tag_terms={"aristocrats": "x"})
    assert [item.theme for item in spec.themes] == ["aristocrats"]


@pytest.mark.parametrize(
    ("phrase", "theme"),
    [
        ("goblins que provocam os oponentes", "goad"),
        ("criaturas que roubam", "theft"),
        ("vampiros atropelando", "keyword:Trample"),
        ("elfos que copiam criaturas", "clones"),
        ("zumbis que reanimam", "reanimator"),
        ("criaturas que morreram", "aristocrats"),
    ],
)
def test_conjugated_verbs_are_recognized(phrase: str, theme: str) -> None:
    assert theme in themes_of(phrase)


def test_verb_forms_never_override_a_term() -> None:
    terms = {"copiar": "clones", "copia": "spellslinger", "ser": "x"}
    forms = with_verb_forms(terms)
    assert forms["copiam"] == "clones"
    assert forms["copia"] == "spellslinger"
    assert "se" not in forms
