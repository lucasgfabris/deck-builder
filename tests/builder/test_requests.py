from deckbuilder.builder.requests import (
    GIVES_EQUIP,
    GIVES_TEAM,
    GIVES_TRIBE,
    HAS_IT,
    MEMBER,
    SOURCES,
    build_requests,
    category,
)
from deckbuilder.enrich.ontology import ANY_TRIBE
from tests.builder.factories import candidate
from tests.enrich.factories import ONTOLOGY

TARGETS = {"tribal": 25, "keyword": 8, "keyword_sources": 3, "theme": 15}


def test_mechanic_with_tribe_targets_the_tribe_and_asks_for_sources() -> None:
    requests = build_requests(["tribal:Vampire", "keyword:Trample"], TARGETS)
    assert [(r.theme, r.target, r.subject) for r in requests] == [
        ("tribal:Vampire", 25, None),
        ("keyword:Trample", 8, "Vampire"),
        (f"keyword:Trample{SOURCES}", 3, "Vampire"),
    ]
    alone = build_requests(["keyword:Flying", "tokens"], TARGETS)
    assert [(r.theme, r.subject) for r in alone] == [("keyword:Flying", None), ("tokens", None)]


def test_only_what_reaches_the_tribe_counts() -> None:
    trample, sources = build_requests(["tribal:Vampire", "keyword:Trample"], TARGETS)[1:]
    team = candidate("Anthem", provides=["keyword:Trample", "grant:Trample:team"])
    tribe = candidate("Lord", provides=["tribal:Vampire", "grant:Trample:Vampire"])
    other_tribe = candidate("Elf Lord", provides=["grant:Trample:Elf"])
    sword = candidate("Sword", types=["Artifact"], provides=["grant:Trample:equip"])
    member = candidate("Vampire", provides=["tribal:Vampire", "has:Trample"])
    outsider = candidate("Elf", provides=["tribal:Elf", "has:Trample", "keyword:Trample"])
    assert category(team, trample) == GIVES_TEAM
    assert category(tribe, trample) == GIVES_TRIBE
    assert category(sword, trample) == GIVES_EQUIP
    assert category(member, trample) == MEMBER
    assert category(other_tribe, trample) is None
    assert category(outsider, trample) is None
    assert category(member, sources) is None and category(team, sources) == GIVES_TEAM

    (flying,) = build_requests(["keyword:Flying"], TARGETS)
    assert category(candidate("Bird", provides=["has:Flying"]), flying) == HAS_IT


def test_generic_tribal_and_labels() -> None:
    (anything,) = build_requests([ANY_TRIBE], TARGETS)
    assert category(candidate("Goblin", provides=["tribal:Goblin"]), anything) == "tribal"
    assert ONTOLOGY.theme_label("keyword:Trample") == "trample (atropelar)"
    assert ONTOLOGY.theme_label("tribal:Elf") == "tribal de Elf"
    assert ONTOLOGY.theme_label(f"keyword:Trample{SOURCES}").startswith("trample (atropelar):")
