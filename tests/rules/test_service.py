import uuid
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.normalize.loader import load_all
from deckbuilder.rules.decklist import parse_decklist
from deckbuilder.rules.ruleset import load_ruleset
from deckbuilder.rules.service import validate_decklist
from deckbuilder.rules.violations import ViolationCode
from tests.normalize.factories import face, scryfall_card, write_jsonl_gz

pytestmark = pytest.mark.db

RULESET = load_ruleset(Path(__file__).resolve().parents[2] / "config" / "rulesets" / "2026-12.yaml")


def load(session_factory: sessionmaker[Session], tmp_path: Path) -> None:
    cards = [
        scryfall_card(
            "Worf, Defiant Commander",
            type_line="Legendary Creature — Klingon Warrior",
            mana_cost="{R}{W}{B}",
            color_identity=["B", "R", "W"],
        ),
        scryfall_card(
            "Brazen Borrower // Petty Theft",
            layout="adventure",
            type_line="Creature — Faerie Rogue // Instant — Adventure",
            mana_cost="{1}{U}{U} // {1}{U}",
            color_identity=["U"],
            card_faces=[
                face("Brazen Borrower", "Creature — Faerie Rogue", mana_cost="{1}{U}{U}"),
                face("Petty Theft", "Instant — Adventure", mana_cost="{1}{U}"),
            ],
        ),
        scryfall_card(
            "Time Warp", type_line="Sorcery", mana_cost="{3}{U}{U}", color_identity=["U"]
        ),
        scryfall_card(
            "Plains", type_line="Basic Land — Plains", color_identity=["W"], mana_cost=""
        ),
        scryfall_card("Sol Ring", type_line="Artifact", color_identity=[], mana_cost="{1}"),
    ]
    tags = [
        {
            "object": "tag",
            "id": str(uuid.uuid4()),
            "slug": "extra-turn",
            "label": "extra turn",
            "type": "oracle",
            "parent_ids": [],
            "child_ids": [],
            "aliases": [],
            "taggings": [{"oracle_id": cards[2]["oracle_id"], "weight": "median"}],
        }
    ]
    load_all(
        session_factory,
        {
            "oracle_cards": write_jsonl_gz(tmp_path / "oracle.jsonl.gz", cards),
            "default_cards": write_jsonl_gz(tmp_path / "default.jsonl.gz", cards),
            "rulings": write_jsonl_gz(tmp_path / "rulings.jsonl.gz", []),
            "oracle_tags": write_jsonl_gz(tmp_path / "tags.jsonl.gz", tags),
        },
    )


def test_validates_list_from_database(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    load(session_factory, tmp_path)
    text = "1 worf, defiant commander\r\n1 Sol Ring\r\n97 Plains\r\n1 Brazen Borrower\r\n"
    with session_factory() as session:
        report = validate_decklist(
            session, parse_decklist(text), ["Worf, Defiant Commander"], RULESET
        )

    assert report.deck.size == 100
    assert [(v.code, v.card) for v in report.violations] == [
        (ViolationCode.COLOR_IDENTITY, "Brazen Borrower // Petty Theft")
    ]
    assert report.minimum_bracket == 1


def test_commander_outside_the_list_unknown_cards_and_tags(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    load(session_factory, tmp_path)
    text = "1 Sol Ring\n96 Plains\n1 Time Warp\n1 Made Up Card\n"
    with session_factory() as session:
        report = validate_decklist(
            session, parse_decklist(text), ["Worf, Defiant Commander"], RULESET, bracket=3
        )

    assert report.deck.size == 100
    assert report.bracket_report.extra_turns == ["Time Warp"]
    assert [(v.code, v.card) for v in report.violations] == [
        (ViolationCode.UNKNOWN_CARD, "Made Up Card"),
        (ViolationCode.COLOR_IDENTITY, "Time Warp"),
    ]
