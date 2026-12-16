from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from deckbuilder import __version__
from deckbuilder.cli import app, format_result
from deckbuilder.ingest.results import DatasetResult, Outcome

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == __version__


@pytest.mark.parametrize(
    ("args", "stage"),
    [
        (["ingest", "--from-snapshot", "data/raw/x.jsonl.gz"], 2),
        (["validate", "lista.txt", "--commander", "Worf, Defiant Commander"], 3),
        (["enrich"], 4),
        (["review"], 4),
        (["index"], 5),
        (["build", "deck de guerreiros"], 7),
    ],
)
def test_unimplemented_commands_fail_with_stage(args: list[str], stage: int) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code == 1
    assert f"etapa {stage}" in result.output


WHEN = datetime(2026, 12, 15, 22, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (
            DatasetResult("scryfall", "oracle_cards", Outcome.DOWNLOADED, WHEN, 24_100_000),
            "scryfall/oracle_cards: baixado, 24,1 MB (2026-12-15 22:01 UTC)",
        ),
        (
            DatasetResult("scryfall", "rulings", Outcome.UNCHANGED, WHEN),
            "scryfall/rulings: sem novidade (2026-12-15 22:01 UTC)",
        ),
        (
            DatasetResult("scryfall", "migrations", Outcome.DOWNLOADED, WHEN, detail="3 novas"),
            "scryfall/migrations: atualizado, 3 novas (2026-12-15 22:01 UTC)",
        ),
        (
            DatasetResult("spellbook", "variants", Outcome.FAILED, detail="HTTP 503"),
            "spellbook/variants: FALHOU: HTTP 503",
        ),
    ],
)
def test_format_result(result: DatasetResult, expected: str) -> None:
    assert format_result(result) == expected
