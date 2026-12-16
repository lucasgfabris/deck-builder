import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.models import (
    Card,
    CardFace,
    CardKeyword,
    CardTag,
    Ruling,
    TagEdge,
)
from deckbuilder.normalize.loader import load_all
from tests.normalize.factories import scryfall_card, write_jsonl_gz

pytestmark = pytest.mark.db

PARENT_TAG = uuid.uuid4()
CHILD_TAG = uuid.uuid4()


def snapshot_set(tmp_path: Path, cards: list[dict[str, Any]], **kwargs: Any) -> dict[str, Path]:
    printings: list[dict[str, Any]] = kwargs.get("printings", cards)
    rulings = [
        {
            "object": "ruling",
            "oracle_id": cards[0]["oracle_id"],
            "source": "wotc",
            "published_at": "2026-01-01",
            "comment": "Regra.",
        },
        {
            "object": "ruling",
            "oracle_id": str(uuid.uuid4()),
            "source": "wotc",
            "published_at": "2026-01-01",
            "comment": "Carta que não existe.",
        },
    ]
    tags = [
        {
            "object": "tag",
            "id": str(PARENT_TAG),
            "slug": "ramp",
            "label": "ramp",
            "type": "oracle",
            "parent_ids": [],
            "child_ids": [str(CHILD_TAG)],
            "aliases": [],
            "taggings": [],
        },
        {
            "object": "tag",
            "id": str(CHILD_TAG),
            "slug": "mana-dork",
            "label": "mana dork",
            "type": "oracle",
            "description": "Criatura que gera mana.",
            "parent_ids": [str(PARENT_TAG)],
            "child_ids": [],
            "aliases": ["dork"],
            "taggings": [
                {"oracle_id": cards[0]["oracle_id"], "weight": "strong"},
                {"oracle_id": str(uuid.uuid4()), "weight": "median"},
            ],
        },
    ]
    return {
        "oracle_cards": write_jsonl_gz(tmp_path / "oracle.jsonl.gz", cards),
        "default_cards": write_jsonl_gz(tmp_path / "default.jsonl.gz", printings),
        "rulings": write_jsonl_gz(tmp_path / "rulings.jsonl.gz", rulings),
        "oracle_tags": write_jsonl_gz(tmp_path / "tags.jsonl.gz", tags),
    }


def count(session_factory: sessionmaker[Session], model: type[Any]) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def test_loads_cards_printings_rulings_and_tags(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    elves = scryfall_card("Llanowar Elves", keywords=[])
    krav = scryfall_card(
        "Krav, the Unredeemed",
        type_line="Legendary Creature — Demon",
        oracle_text="Partner with Regna, the Redeemer (When this creature enters...)",
        keywords=["Partner with"],
    )
    regna = scryfall_card(
        "Regna, the Redeemer",
        type_line="Legendary Creature — Angel",
        oracle_text="Partner with Krav, the Unredeemed (When this creature enters...)",
        keywords=["Partner with"],
    )
    arena_only = scryfall_card("Digital Thing", games=["arena"])
    digital_pick = scryfall_card("Old Card", games=["mtgo"])
    paper_reprint = dict(digital_pick, id=str(uuid.uuid4()), games=["paper", "mtgo"])
    cards = [elves, krav, regna, arena_only, digital_pick]

    summary = load_all(
        session_factory,
        snapshot_set(tmp_path, cards, printings=[*cards, paper_reprint, scryfall_card("Orphan")]),
    )

    assert summary.cards == 5
    assert summary.paper_cards == 4
    assert summary.rulings == 1
    assert summary.tags == 2
    assert summary.taggings == 1
    with session_factory() as session:
        by_name = {card.name: card for card in session.scalars(select(Card))}
        assert by_name["Llanowar Elves"].paper_available is True
        assert by_name["Digital Thing"].paper_available is False
        assert by_name["Old Card"].paper_available is True
        assert by_name["Krav, the Unredeemed"].partner_with_oracle_id == uuid.UUID(
            regna["oracle_id"]
        )
        assert session.scalar(select(func.count()).select_from(CardKeyword)) == 2
        edge = session.scalars(select(TagEdge)).one()
        assert (edge.parent_id, edge.child_id) == (PARENT_TAG, CHILD_TAG)
        tagging = session.scalars(select(CardTag)).one()
        assert (tagging.tag_id, tagging.weight, tagging.source) == (CHILD_TAG, "strong", "tagger")


def test_reload_removes_cards_missing_from_new_snapshot(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    keep = scryfall_card("Keep")
    gone = scryfall_card("Gone")
    load_all(session_factory, snapshot_set(tmp_path / "v1", [keep, gone]))
    load_all(session_factory, snapshot_set(tmp_path / "v2", [keep]))

    with session_factory() as session:
        assert list(session.scalars(select(Card.name))) == ["Keep"]
    assert count(session_factory, CardFace) == 1
    assert count(session_factory, Ruling) == 1


def test_reload_is_idempotent(session_factory: sessionmaker[Session], tmp_path: Path) -> None:
    snapshots = snapshot_set(tmp_path, [scryfall_card("A"), scryfall_card("B")])
    load_all(session_factory, snapshots)
    load_all(session_factory, snapshots)
    assert count(session_factory, Card) == 2
    assert count(session_factory, CardFace) == 2
    assert count(session_factory, CardTag) == 1
