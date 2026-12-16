from pathlib import Path

import pytest

from deckbuilder.rules import companion
from deckbuilder.rules.cards import CardInfo
from deckbuilder.rules.ruleset import Ruleset, load_ruleset
from deckbuilder.rules.validator import validate
from deckbuilder.rules.violations import ViolationCode
from tests.rules.factories import B, G, R, W, card, commander, deck_of, filler

RULESET = load_ruleset(Path(__file__).resolve().parents[2] / "config" / "rulesets" / "2026-12.yaml")


def codes(
    commanders: list[CardInfo],
    cards: list[CardInfo],
    ruleset: Ruleset = RULESET,
    **kwargs: object,
) -> list[tuple[ViolationCode, str | None]]:
    bracket = kwargs.pop("bracket", None)
    deck, info = deck_of(commanders, cards, **kwargs)  # type: ignore[arg-type]
    return [
        (violation.code, violation.card)
        for violation in validate(deck, ruleset, info, bracket)  # type: ignore[arg-type]
    ]


def test_hundred_cards_with_commander_is_valid() -> None:
    assert codes([commander()], filler(99)) == []


@pytest.mark.parametrize("size", [98, 100])
def test_wrong_size(size: int) -> None:
    assert codes([commander()], filler(size)) == [(ViolationCode.DECK_SIZE, None)]


def test_unknown_cards_count_in_the_size() -> None:
    result = codes([commander()], filler(98), unknown={"Made Up Card": 1})
    assert result == [(ViolationCode.UNKNOWN_CARD, "Made Up Card")]


@pytest.mark.parametrize(
    "outside",
    [
        card("Cultivate", "Sorcery", color_identity_mask=G),
        # Híbrido e símbolo no texto já vêm na identidade de cor do Scryfall.
        card("Kitchen Finks", "Creature", color_identity_mask=W | G),
        card("Bloom Tender", "Creature", color_identity_mask=G),
    ],
)
def test_card_outside_commander_identity(outside: CardInfo) -> None:
    assert codes([commander()], [*filler(98), outside]) == [
        (ViolationCode.COLOR_IDENTITY, outside.name)
    ]


def test_colorless_commander_only_accepts_wastes() -> None:
    plains = card("Plains", "Land", is_basic=True, color_identity_mask=W)
    wastes = card("Wastes", "Land", is_basic=True)
    snow_plains = card("Snow-Covered Plains", "Land", is_basic=True)
    result = codes(
        [commander("Kozilek", identity=0)],
        [*filler(95), plains, wastes, snow_plains],
        copies={"Wastes": 2},
    )
    assert result == [
        (ViolationCode.COLOR_IDENTITY, "Plains"),
        (ViolationCode.COLOR_IDENTITY, "Snow-Covered Plains"),
    ]


def test_two_copies_break_singleton_but_basics_do_not() -> None:
    bolt = card("Lightning Bolt", "Instant", color_identity_mask=R)
    mountain = card("Mountain", "Land", is_basic=True, color_identity_mask=R)
    result = codes(
        [commander()], [*filler(87), bolt, mountain], copies={"Lightning Bolt": 2, "Mountain": 10}
    )
    assert result == [(ViolationCode.SINGLETON, "Lightning Bolt")]


def test_commander_listed_again_breaks_singleton() -> None:
    leader = commander()
    assert codes([leader], [*filler(98), leader]) == [(ViolationCode.SINGLETON, "Leader")]


def test_any_number_and_up_to_n() -> None:
    rats = card("Relentless Rats", "Creature", color_identity_mask=B, deck_limit=-1)
    dwarves = card("Seven Dwarves", "Creature", color_identity_mask=R, deck_limit=7)
    ok = codes(
        [commander()],
        [*filler(62), rats, dwarves],
        copies={"Relentless Rats": 30, "Seven Dwarves": 7},
    )
    assert ok == []
    too_many = codes(
        [commander()],
        [*filler(61), rats, dwarves],
        copies={"Relentless Rats": 30, "Seven Dwarves": 8},
    )
    assert too_many == [(ViolationCode.SINGLETON, "Seven Dwarves")]


def test_banned_not_legal_and_not_paper() -> None:
    crypt = card("Mana Crypt", commander_legality="banned")
    silver = card("Silver Border", commander_legality="not_legal")
    digital = card("Arena Only", paper_available=False)
    assert codes([commander()], [*filler(96), crypt, silver, digital]) == [
        (ViolationCode.NOT_PAPER, "Arena Only"),
        (ViolationCode.BANNED, "Mana Crypt"),
        (ViolationCode.BANNED, "Silver Border"),
    ]


def test_ruleset_override_wins_over_scryfall() -> None:
    lotus = card("Jeweled Lotus")
    ruleset = RULESET.model_copy(update={"banlist_overrides": {"Jeweled Lotus": "banned"}})
    assert codes([commander()], [*filler(98), lotus], ruleset) == [
        (ViolationCode.BANNED, "Jeweled Lotus")
    ]
    griselbrand = card(
        "Griselbrand", "Creature", color_identity_mask=B, commander_legality="banned"
    )
    ruleset = RULESET.model_copy(update={"banlist_overrides": {"Griselbrand": "legal"}})
    assert codes([commander()], [*filler(98), griselbrand], ruleset) == []


def test_commander_must_be_eligible() -> None:
    bear = card("Grizzly Bears", "Creature")
    assert codes([bear], filler(99)) == [(ViolationCode.COMMANDER_INVALID, "Grizzly Bears")]
    assert codes([], filler(100)) == [(ViolationCode.COMMANDER_INVALID, None)]


def test_partner_pairs() -> None:
    def partner(name: str, **fields: object) -> CardInfo:
        return commander(name, identity=W, **fields)  # type: ignore[arg-type]

    assert (
        codes(
            [partner("A", partner_kind="partner"), partner("B", partner_kind="partner")], filler(98)
        )
        == []
    )
    no_partner = codes([partner("A", partner_kind="partner"), partner("B")], filler(98))
    assert no_partner == [(ViolationCode.PARTNER_INVALID, None)]

    groups = [
        partner("A", partner_kind="partner_group", partner_value="Friends forever"),
        partner("B", partner_kind="partner_group", partner_value="Survivors"),
    ]
    assert codes(groups, filler(98)) == [(ViolationCode.PARTNER_INVALID, None)]


def test_partner_with_only_the_named_card() -> None:
    krav = commander("Krav", identity=B, partner_kind="partner_with")
    regna = commander(
        "Regna", identity=W, partner_kind="partner_with", partner_with_oracle_id=krav.oracle_id
    )
    krav = CardInfo(**{**krav.__dict__, "partner_with_oracle_id": regna.oracle_id})
    assert codes([krav, regna], filler(98)) == []
    other = commander("Other", identity=W, partner_kind="partner_with")
    assert codes([krav, other], filler(98)) == [(ViolationCode.PARTNER_INVALID, None)]


def test_background_and_doctor_pairs() -> None:
    chooser = commander("Wilson", identity=G, partner_kind="choose_background")
    background = card(
        "Raised by Giants", "Enchantment", color_identity_mask=G, partner_kind="background"
    )
    assert codes([chooser, background], filler(98)) == []
    assert codes([background], filler(99)) == [
        (ViolationCode.COMMANDER_INVALID, "Raised by Giants")
    ]

    doctor = commander("The Tenth Doctor", identity=R, partner_kind="doctor")
    companion = commander("Rose Tyler", identity=W, partner_kind="doctors_companion")
    assert codes([doctor, companion], filler(98)) == []


def test_more_than_two_commanders() -> None:
    trio = [commander(name, partner_kind="partner") for name in "ABC"]
    assert codes(trio, filler(97)) == [(ViolationCode.COMMANDER_INVALID, None)]


def test_lutri_is_a_normal_card_but_not_a_companion() -> None:
    lutri = card(
        "Lutri, the Spellchaser", "Creature", color_identity_mask=R, keywords={"Companion"}
    )
    assert codes([commander()], [*filler(98), lutri]) == []
    assert codes([commander()], filler(99), companion=lutri) == [
        (ViolationCode.COMPANION_INVALID, "Lutri, the Spellchaser")
    ]


def test_companion_outside_identity() -> None:
    lurrus = card(
        "Lurrus of the Dream-Den", "Creature", color_identity_mask=W | B | G, keywords={"Companion"}
    )
    assert (ViolationCode.COLOR_IDENTITY, "Lurrus of the Dream-Den") in codes(
        [commander()], filler(99), companion=lurrus
    )


def companion_problems(
    name: str, cards: list[CardInfo], leader: CardInfo | None = None
) -> list[str]:
    leader = leader or commander(cmc=2.0)
    chosen = card(name, "Creature", keywords={"Companion"})
    deck, info = deck_of([leader], [*cards, *filler(99 - len(cards))], companion=chosen)
    return [
        v.message
        for v in validate(deck, RULESET, info)
        if v.code is ViolationCode.COMPANION_INVALID
    ]


def test_lurrus_condition() -> None:
    assert companion_problems(
        "Lurrus of the Dream-Den",
        [card("Big", "Creature", cmc=5.0), card("Spell", "Sorcery", cmc=5.0)],
    ) == ["exige toda permanente com valor de mana 2 ou menos; quebram: Big"]


def test_jegantha_condition() -> None:
    broken = companion_problems(
        "Jegantha, the Wellspring",
        [card("Twin", mana_cost="{R}{R}"), card("Mixed", mana_cost="{1}{R}{G}")],
    )
    assert broken == ["exige nenhum símbolo de mana repetido no custo; quebram: Twin"]


def test_kaheera_accepts_changelings() -> None:
    cards = [
        card("Cat", "Creature", subtypes={"Cat"}),
        card("Shapeshifter", "Creature", keywords={"Changeling"}),
        card("Bear", "Creature", subtypes={"Bear"}),
    ]
    assert companion_problems("Kaheera, the Orphanguard", cards, commander(subtypes={"Beast"})) == [
        "exige toda criatura é Cat, Elemental, Nightmare, Dinosaur ou Beast; quebram: Bear"
    ]


def broken_by(name: str, cards: list[CardInfo]) -> list[str]:
    check, _ = companion.CHECKS[name]
    return [item.name for item in check(cards)]


def test_umori_needs_a_shared_card_type() -> None:
    land = card("Forest", "Land")
    creature = card("Bear", "Creature")
    artifact_creature = card("Golem", "Artifact", "Creature")
    assert broken_by("Umori, the Collector", [land, creature, artifact_creature]) == []
    assert broken_by(
        "Umori, the Collector", [creature, artifact_creature, card("Bolt", "Instant")]
    ) == ["Bolt"]


def test_zirda_needs_activated_abilities_on_permanents() -> None:
    cards = [
        card("Signet", "Artifact", oracle_text="{1}, {T}: Add {W}{B}."),
        card("Sword", "Artifact", keywords={"Equip"}),
        card("Altar", "Artifact", oracle_text="Sacrifice a creature: Add {C}{C}."),
        card("Plains", "Land", is_basic=True),
        card("Anthem", "Enchantment", oracle_text='Creatures you control have "{T}: Scry 1."'),
        card("Bolt", "Instant"),
    ]
    assert broken_by("Zirda, the Dawnwaker", cards) == ["Anthem"]


def test_parity_and_mana_value_companions() -> None:
    cards = [card("Land", "Land"), card("Two", cmc=2.0), card("Three", cmc=3.0)]
    assert broken_by("Gyruda, Doom of Depths", cards) == ["Three"]
    assert broken_by("Obosh, the Preypiercer", cards) == ["Two"]
    assert broken_by("Keruga, the Macrosage", cards) == ["Two"]
    assert broken_by("Yorion, Sky Nomad", cards) != []


def test_unimplemented_companion() -> None:
    assert companion_problems("Future Companion", []) == [
        "condição deste companion ainda não implementada"
    ]


def test_bracket_checked_only_when_asked() -> None:
    tutors = [
        card(f"Tutor {i}", game_changer=True, game_changer_category="tutor") for i in range(4)
    ]
    assert codes([commander()], [*filler(95), *tutors]) == []
    assert codes([commander()], [*filler(95), *tutors], bracket=3) == [
        (ViolationCode.BRACKET, None)
    ]
