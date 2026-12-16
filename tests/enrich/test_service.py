import uuid
from pathlib import Path

import pytest
from sqlalchemy import insert, select
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from deckbuilder import cli
from deckbuilder.db.base import table_of
from deckbuilder.db.models import Card, CardFeature
from deckbuilder.enrich.extractor import PROVIDES, ROLE, RULES, TAGS
from deckbuilder.enrich.features import effective_features
from deckbuilder.enrich.ontology import Strength
from deckbuilder.enrich.service import run_extraction
from deckbuilder.normalize.loader import load_all
from tests.enrich.factories import ONTOLOGY
from tests.normalize.factories import scryfall_card, write_jsonl_gz

pytestmark = pytest.mark.db


def load(session_factory: sessionmaker[Session], tmp_path: Path) -> list[dict[str, object]]:
    cards = [
        scryfall_card(
            "Wrath of God",
            type_line="Sorcery",
            oracle_text="Destroy all creatures. They can't be regenerated.",
        ),
        scryfall_card("Mystic Thing", type_line="Artifact", oracle_text="Whatever it does."),
        scryfall_card(
            "Banned Wrath",
            type_line="Sorcery",
            oracle_text="Destroy all creatures.",
            legalities={"commander": "banned"},
        ),
    ]
    tags = [
        {
            "object": "tag",
            "id": str(ONTOLOGY.oracle_tags["ramp"]),
            "slug": "ramp",
            "label": "ramp",
            "type": "oracle",
            "parent_ids": [],
            "child_ids": [],
            "aliases": [],
            "taggings": [{"oracle_id": cards[1]["oracle_id"], "weight": "median"}],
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
    return cards


def roles_by_name(session: Session) -> dict[str, set[tuple[str, str]]]:
    rows = session.execute(
        select(Card.name, CardFeature.feature, CardFeature.source)
        .join(CardFeature, CardFeature.oracle_id == Card.oracle_id)
        .where(CardFeature.relation == ROLE)
    )
    found: dict[str, set[tuple[str, str]]] = {}
    for name, feature, source in rows:
        found.setdefault(name, set()).add((feature, source))
    return found


def test_extraction_covers_the_pool_and_is_idempotent(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    load(session_factory, tmp_path)
    first = run_extraction(session_factory, ONTOLOGY)
    second = run_extraction(session_factory, ONTOLOGY)

    assert first.cards == second.cards == 2
    assert first.features == second.features
    with session_factory() as session:
        found = roles_by_name(session)
    assert ("board_wipe", RULES) in found["Wrath of God"]
    assert found["Mystic Thing"] == {("ramp", TAGS)}
    assert "Banned Wrath" not in found


def test_effective_features_join_sources_and_drop_weak(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    cards = load(session_factory, tmp_path)
    wrath, other = (uuid.UUID(str(card["oracle_id"])) for card in cards[:2])
    rows = [
        (wrath, "board_wipe", ROLE, RULES, Strength.STRONG),
        (wrath, "board_wipe", ROLE, TAGS, Strength.MEDIAN),
        (wrath, "removal", ROLE, TAGS, Strength.WEAK),
        (wrath, "graveyard", PROVIDES, RULES, Strength.MEDIAN),
    ]
    with session_factory.begin() as session:
        session.execute(
            insert(table_of(CardFeature)),
            [
                {
                    "oracle_id": oracle_id,
                    "feature": feature,
                    "relation": relation,
                    "source": source,
                    "strength": int(strength),
                    "evidence": None,
                }
                for oracle_id, feature, relation, source, strength in rows
            ],
        )
    with session_factory() as session:
        result = effective_features(session, [wrath, other])

    assert result == {
        wrath: {("board_wipe", ROLE), ("graveyard", PROVIDES)},
        other: set(),
    }


def test_cli_enrich(
    session_factory: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    load(session_factory, tmp_path)
    monkeypatch.setattr(cli, "get_sessionmaker", lambda: session_factory)

    result = CliRunner().invoke(cli.app, ["enrich"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("enrich: 2 cartas, ")
