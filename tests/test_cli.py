import pytest
from typer.testing import CliRunner

from deckbuilder import __version__
from deckbuilder.cli import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == __version__


@pytest.mark.parametrize(
    ("args", "stage"),
    [
        (["ingest"], 1),
        (["validate", "example-list.txt", "--commander", "Worf, Defiant Commander"], 3),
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
