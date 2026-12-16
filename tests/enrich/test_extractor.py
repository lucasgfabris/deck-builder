import uuid

from deckbuilder.enrich.extractor import CONSUMES, PROVIDES, ROLE, RULES, TAGS, Feature, extract
from deckbuilder.enrich.ontology import Strength
from tests.enrich.factories import ONTOLOGY, TRIBES, tag_index, tagged, view


def features(card, index=None) -> set[tuple[str, str, str]]:  # type: ignore[no-untyped-def]
    found = extract(card, ONTOLOGY, index or tag_index(), TRIBES)
    return {(f.feature, f.relation, f.source) for f in found}


def test_sacrifice_outlet_provides_aristocrats() -> None:
    card = view("Sacrifice another creature: Scry 1.")
    assert ("aristocrats", PROVIDES, RULES) in features(card)


def test_death_trigger_consumes_aristocrats() -> None:
    card = view("Whenever a creature you control dies, each opponent loses 1 life.")
    found = features(card)
    assert ("aristocrats", CONSUMES, RULES) in found
    assert ("drain", PROVIDES, RULES) in found


def test_token_maker_provides_tokens() -> None:
    card = view("When CARDNAME enters, create two 1/1 white Soldier creature tokens.")
    found = features(card)
    assert ("tokens", PROVIDES, RULES) in found
    assert ("go_wide", PROVIDES, RULES) in found
    assert ("blink", CONSUMES, RULES) in found


def test_roles_from_text() -> None:
    assert ("ramp", ROLE, RULES) in features(view("{T}: Add {C}{C}.", "Artifact"))
    assert ("ramp", ROLE, RULES) not in features(view("{T}: Add {C}.", "Land"))
    assert ("removal", ROLE, RULES) in features(view("Destroy target creature.", "Instant"))
    assert ("board_wipe", ROLE, RULES) in features(view("Destroy all creatures.", "Sorcery"))
    assert ("counterspell", ROLE, RULES) in features(view("Counter target spell.", "Instant"))
    assert ("ramp", ROLE, RULES) in features(
        view("Blue spells you cast cost {1} less to cast.", "Artifact")
    )


def test_text_traps_are_not_roles() -> None:
    graveyard_exile = view("{2}{B}, {T}: Exile target creature card from a graveyard.")
    assert ("removal", ROLE, RULES) not in features(graveyard_exile)
    shrink = view("Target creature gets -4/-0 until end of turn.", "Instant")
    assert ("removal", ROLE, RULES) not in features(shrink)
    fetch = view(
        "Search your library for a Mountain or Forest card, put it onto the battlefield.", "Land"
    )
    assert ("ramp", ROLE, RULES) not in features(fetch)
    land_tutor = view(
        "Search your library for a basic land card, put it into your hand.", "Sorcery"
    )
    assert ("tutor", ROLE, RULES) not in features(land_tutor)
    assert ("tutor", ROLE, RULES) in features(
        view("Search your library for a card, put that card into your hand.", "Sorcery")
    )


def test_tag_matches_descendants_and_respects_exclusions() -> None:
    creature_removal = uuid.uuid4()
    extra = {"removal-creature": creature_removal}
    index = tag_index(extra=extra, edges=[("removal", "removal-creature"), ("removal", "sweeper")])
    spot = view("", "Instant", tags=tagged("removal-creature", extra=extra))
    assert ("removal", ROLE, TAGS) in features(spot, index)
    wipe = view("", "Sorcery", tags=tagged("sweeper"))
    found = features(wipe, index)
    assert ("board_wipe", ROLE, TAGS) in found
    assert ("removal", ROLE, TAGS) not in found


def test_tag_strength_and_evidence() -> None:
    card = view("", "Artifact", tags={ONTOLOGY.tag_id("ramp"): Strength.VERY_STRONG})
    (ramp,) = [f for f in extract(card, ONTOLOGY, tag_index(), TRIBES) if f.feature == "ramp"]
    assert ramp == Feature("ramp", ROLE, TAGS, Strength.VERY_STRONG, "tag:ramp")


def test_tribal_provides_and_consumes() -> None:
    lord = view("Other Elves you control get +1/+1.", subtypes={"Elf", "Druid"})
    found = features(lord)
    assert ("tribal:Elf", PROVIDES, RULES) in found
    assert ("tribal:Elf", CONSUMES, RULES) in found
    maker = view("Create a 2/2 black Zombie creature token.", "Sorcery")
    found = features(maker)
    assert ("tribal:Zombie", PROVIDES, RULES) in found
    assert ("tribal:Zombie", CONSUMES, RULES) not in found


def test_supertype_pattern_marks_snow_permanents() -> None:
    assert ("snow", PROVIDES, RULES) in features(view("", "Land", supertypes=frozenset({"Snow"})))
    assert ("snow", PROVIDES, RULES) not in features(view("", "Land"))


def test_power_patterns_split_big_and_small_creatures() -> None:
    big = features(view("", power="6"))
    small = features(view("", power="1"))
    star = features(view("", power="*"))
    assert ("big_creatures", PROVIDES, RULES) in big
    assert ("small_creatures", PROVIDES, RULES) not in big
    assert ("small_creatures", PROVIDES, RULES) in small
    assert ("big_creatures", PROVIDES, RULES) not in small | star
    assert ("big_creatures", PROVIDES, RULES) not in features(view("", "Artifact", power="6"))
