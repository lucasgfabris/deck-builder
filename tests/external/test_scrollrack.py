import pytest

from deckbuilder.external.scrollrack import to_scrollrack_list, validate_commander
from deckbuilder.ingest.http import RateLimitedClient

pytestmark = pytest.mark.external

COMMANDER = "Worf, Defiant Commander"


def test_format_has_commander_and_mainboard_sections() -> None:
    text = to_scrollrack_list([COMMANDER], [(1, "Sol Ring"), (5, "Plains")])
    assert text == f"~~Commanders~~\n1 {COMMANDER}\n\n~~Mainboard~~\n1 Sol Ring\n5 Plains"


def test_scrollrack_rejects_banned_card() -> None:
    cards = [(1, "Mana Crypt"), (49, "Plains"), (49, "Mountain")]
    with RateLimitedClient() as client:
        result = validate_commander(client, [COMMANDER], cards)
    assert not result.valid
    assert any("Mana Crypt" in error for error in result.errors)


def test_scrollrack_accepts_basic_deck() -> None:
    cards = [(1, "Sol Ring"), (33, "Plains"), (33, "Mountain"), (32, "Swamp")]
    with RateLimitedClient() as client:
        result = validate_commander(client, [COMMANDER], cards)
    assert result.valid, result.errors
