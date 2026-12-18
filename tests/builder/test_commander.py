from deckbuilder.builder.commander import choose_commander
from tests.builder.factories import candidate


def test_without_creatures_the_commander_needs_themes_that_survive_the_veto() -> None:
    sacrifice = candidate("Sac Boss", consumes=["aristocrats"], commander=True, popularity=1.0)
    spells = candidate("Spell Boss", consumes=["spellslinger"], commander=True, popularity=0.2)
    pool = [sacrifice, spells]
    pool += [candidate(f"Fodder {i}", provides=["aristocrats"]) for i in range(40)]
    pool += [
        candidate(f"Altar {i}", provides=["aristocrats"], types=["Artifact"]) for i in range(5)
    ]
    pool += [
        candidate(f"Bolt {i}", provides=["spellslinger"], types=["Instant"]) for i in range(40)
    ]
    kept = [card for card in pool if "Creature" not in card.card.types]

    assert choose_commander(pool, {}, None).chosen.name == "Sac Boss"  # type: ignore[union-attr]
    choice = choose_commander(pool, {}, None, deck_pool=kept)
    assert choice is not None and choice.chosen.name == "Spell Boss"
