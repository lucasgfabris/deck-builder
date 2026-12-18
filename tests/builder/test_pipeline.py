"""Etapa 7 de ponta a ponta, num banco pequeno: carga, features, índice, combos e `build`."""

import gzip
from pathlib import Path
from typing import Any

import orjson
import pytest
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from deckbuilder import cli
from deckbuilder.builder.service import Options, build_deck
from deckbuilder.config import Settings
from deckbuilder.db.migrate import upgrade_schema
from deckbuilder.enrich.service import run_extraction
from deckbuilder.normalize.loader import load_all
from deckbuilder.rules.decklist import parse_decklist
from deckbuilder.rules.service import validate_decklist
from deckbuilder.synergy.combos import load_combos
from tests.builder.factories import RULESET
from tests.enrich.factories import ONTOLOGY
from tests.normalize.factories import scryfall_card, write_jsonl_gz

pytestmark = pytest.mark.db

BASICS = {"W": "Plains", "R": "Mountain", "U": "Island"}


def cards() -> list[dict[str, Any]]:
    found = [
        scryfall_card(
            "Ragna, Goblin Queen",
            type_line="Legendary Creature — Goblin Noble",
            mana_cost="{2}{R}{W}",
            cmc=4.0,
            color_identity=["R", "W"],
            oracle_text=(
                "Other Goblins you control get +1/+1.\n"
                "Whenever a Goblin you control attacks, draw a card."
            ),
            edhrec_rank=10,
        )
    ]
    for i in range(80):
        color = "R" if i % 2 else "W"
        found.append(
            scryfall_card(
                f"Goblin Raider {i}",
                type_line="Creature — Goblin Warrior",
                mana_cost=f"{{{1 + i % 4}}}{{{color}}}",
                cmc=float(2 + i % 4),
                color_identity=[color],
                oracle_text="Haste",
                edhrec_rank=100 + i,
            )
        )
    for i in range(20):
        found.append(
            scryfall_card(
                f"Firebolt {i}",
                type_line="Instant",
                mana_cost="{R}",
                cmc=1.0,
                color_identity=["R"],
                oracle_text="Firebolt deals 3 damage to target creature.",
                edhrec_rank=300 + i,
            )
        )
    found += [
        scryfall_card(
            "Mind Stone",
            type_line="Artifact",
            mana_cost="{2}",
            cmc=2.0,
            color_identity=[],
            oracle_text="{T}: Add {C}.",
            edhrec_rank=5,
        ),
        scryfall_card(
            "Blue Wizard",
            type_line="Creature — Human Wizard",
            mana_cost="{U}",
            color_identity=["U"],
            colors=["U"],
            oracle_text="Flying",
        ),
        scryfall_card(
            "Battlefield Forge",
            type_line="Land",
            mana_cost="",
            cmc=0.0,
            color_identity=["R", "W"],
            produced_mana=["C", "R", "W"],
            oracle_text="{T}: Add {C}.\n{T}: Add {R} or {W}.",
            edhrec_rank=50,
        ),
    ]
    found += [
        scryfall_card(
            name,
            type_line=f"Basic Land — {name}",
            mana_cost="",
            cmc=0.0,
            color_identity=[color],
            produced_mana=[color],
            oracle_text=f"({{T}}: Add {{{color}}}.)",
        )
        for color, name in BASICS.items()
    ]
    return found


@pytest.fixture
def loaded(session_factory: sessionmaker[Session], tmp_path: Path) -> list[dict[str, Any]]:
    rows = cards()
    load_all(
        session_factory,
        {
            "oracle_cards": write_jsonl_gz(tmp_path / "oracle.jsonl.gz", rows),
            "default_cards": write_jsonl_gz(tmp_path / "default.jsonl.gz", rows),
            "rulings": write_jsonl_gz(tmp_path / "rulings.jsonl.gz", []),
            "oracle_tags": write_jsonl_gz(tmp_path / "tags.jsonl.gz", []),
        },
    )
    run_extraction(session_factory, ONTOLOGY)
    combo = {
        "variants": [
            {
                "id": "1-2",
                "status": "OK",
                "requires": [],
                "legalities": {"commander": True},
                "uses": [
                    {"card": {"oracleId": rows[1]["oracle_id"]}, "quantity": 1},
                    {"card": {"oracleId": rows[3]["oracle_id"]}, "quantity": 1},
                ],
                "produces": [{"feature": {"name": "Infinite damage"}}],
            }
        ]
    }
    path = tmp_path / "variants.json.gz"
    path.write_bytes(gzip.compress(orjson.dumps(combo)))
    assert load_combos(session_factory, path) == 1
    return rows


def settings() -> Settings:
    root = Path(__file__).resolve().parents[2]
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        rulesets_dir=root / "config" / "rulesets",
        ontology_dir=root / "config" / "ontology",
        archetypes_dir=root / "config" / "archetypes",
    )


def test_build_is_valid_deterministic_and_respects_combos(
    session_factory: sessionmaker[Session], loaded: list[dict[str, Any]]
) -> None:
    options = Options(commanders=["Ragna, Goblin Queen"], bracket=2)
    with session_factory() as session:
        first, _ = build_deck(session, settings(), "goblins atacando", options, None)
        second, _ = build_deck(session, settings(), "goblins atacando", options, None)
        names = [card.name for card in first.spells]
        assert first.size == 100
        assert names == [card.name for card in second.spells]
        assert "Blue Wizard" not in names
        assert not {"Goblin Raider 0", "Goblin Raider 2"} <= set(names)  # combo fora do bracket 2
        assert first.basic_counts.keys() <= {"Plains", "Mountain"}

        lines = [card.name for card in (*first.spells, *first.lands)]
        lines += [f"{count} {name}" for name, count in first.basic_counts.items()]
        report = validate_decklist(
            session, parse_decklist("\n".join(lines)), ["Ragna, Goblin Queen"], RULESET, bracket=2
        )
    assert report.valid, report.violations


def test_vetoed_card_type_stays_out_even_when_asked_for(
    session_factory: sessionmaker[Session], loaded: list[dict[str, Any]]
) -> None:
    options = Options(commanders=["Ragna, Goblin Queen"])
    with session_factory() as session:
        result, _ = build_deck(
            session, settings(), 'sem criaturas, quero "Goblin Raider 3"', options, None
        )
    assert result.size == 100
    assert not [card.name for card in result.spells if "Creature" in card.card.types]
    assert "Goblin Raider 3 ficou de fora: o pedido não quer cartas desse tipo." in result.warnings


def test_deck_out_writes_both_files(
    session_factory: sessionmaker[Session],
    loaded: list[dict[str, Any]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "get_sessionmaker", lambda: session_factory)
    monkeypatch.setattr(cli, "get_settings", settings)
    args = ["Comandante Ragna, goblins", "--out", str(tmp_path / "d")]

    result = CliRunner().invoke(cli.deck_app, args)
    assert result.exit_code == 0, result.output
    text = (tmp_path / "d" / "deck.txt").read_bytes().decode("utf-8")
    assert text.startswith("1 Ragna, Goblin Queen\r\n\r\n")
    assert sum(int(line.split(" ", 1)[0]) for line in text.splitlines() if line) == 100
    markdown = (tmp_path / "d" / "deck.md").read_text(encoding="utf-8")
    assert "## O que foi entendido" in markdown and "tribal de Goblin" in markdown


def test_deck_prints_the_list_and_saves_only_when_asked(
    session_factory: sessionmaker[Session],
    loaded: list[dict[str, Any]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "get_sessionmaker", lambda: session_factory)
    monkeypatch.setattr(cli, "get_settings", settings)
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    monkeypatch.setattr(cli, "desktop_dir", lambda: desktop)

    shown = CliRunner().invoke(cli.deck_app, ["Comandante Ragna, goblins"])
    assert shown.exit_code == 0, shown.output
    assert shown.stdout.startswith("1 Ragna, Goblin Queen\n\n")
    assert sum(int(line.split(" ", 1)[0]) for line in shown.stdout.splitlines() if line) == 100
    assert "Temas: tribal de Goblin" in shown.stderr
    assert not list(desktop.iterdir())

    for _ in range(2):
        saved = CliRunner().invoke(cli.deck_app, ["Comandante Ragna, goblins", "--salvar"])
        assert saved.exit_code == 0, saved.output
    assert sorted(path.name for path in desktop.iterdir()) == ["deck-ragna", "deck-ragna-2"]
    assert (desktop / "deck-ragna" / "deck.txt").read_bytes() == (
        desktop / "deck-ragna-2" / "deck.txt"
    ).read_bytes()

    explained = CliRunner().invoke(cli.deck_app, ["Comandante Ragna, goblins", "--explicar"])
    assert "## O que foi entendido" in explained.stdout


def test_deck_on_an_empty_database_points_to_ingest(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "get_sessionmaker", lambda: session_factory)
    monkeypatch.setattr(cli, "get_settings", settings)

    result = CliRunner().invoke(cli.deck_app, ["goblins"])
    assert result.exit_code == 1
    assert "o banco está vazio" in result.stderr
    assert "deckbuilder ingest" in result.stderr


def test_schema_upgrade_is_a_no_op_when_current(session_factory: sessionmaker[Session]) -> None:
    assert upgrade_schema(session_factory.kw["bind"]) is False


def test_deck_refuses_an_idea_with_nothing_that_exists(
    session_factory: sessionmaker[Session],
    loaded: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "get_sessionmaker", lambda: session_factory)
    monkeypatch.setattr(cli, "get_settings", settings)

    refused = CliRunner().invoke(cli.deck_app, ["deck de patos"])
    assert refused.exit_code == 1
    assert 'não reconheci nada nesta ideia: "patos"' in refused.stderr
    assert refused.stdout == ""

    partial = CliRunner().invoke(cli.deck_app, ["Comandante Ragna, goblins e patos"])
    assert partial.exit_code == 0, partial.output
    assert 'aviso: ignorei "patos"' in partial.stderr
