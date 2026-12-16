from pathlib import Path
from typing import Annotated

import typer

from deckbuilder import __version__
from deckbuilder.config import get_settings
from deckbuilder.db.session import get_sessionmaker
from deckbuilder.ingest.http import RateLimitedClient
from deckbuilder.ingest.results import DatasetResult, Outcome
from deckbuilder.ingest.service import run_ingest
from deckbuilder.normalize.loader import LoadSummary
from deckbuilder.normalize.service import LoadError, dataset_of, run_load

app = typer.Typer(
    help="Monta decks Commander a partir de uma ideia em linguagem natural.",
    no_args_is_help=True,
)


def _not_implemented(stage: int) -> None:
    typer.echo(f"Ainda não implementado (etapa {stage} do plano).", err=True)
    raise typer.Exit(code=1)


def _version(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Mostra a versão.")
    ] = False,
) -> None:
    pass


@app.command()
def ingest(
    from_snapshot: Annotated[
        Path | None,
        typer.Option(
            help="Recarrega a base usando este snapshot do Scryfall, sem baixar nada.",
            exists=True,
            dir_okay=False,
        ),
    ] = None,
    reload: Annotated[
        bool, typer.Option("--reload", help="Recarrega os snapshots já baixados, sem baixar nada.")
    ] = False,
) -> None:
    """Baixa os dados novos do Scryfall e do Commander Spellbook e carrega a base."""
    session_factory = get_sessionmaker()
    failed = False
    if from_snapshot is None and not reload:
        with RateLimitedClient() as client:
            results = run_ingest(client, session_factory, get_settings().data_dir)
        for result in results:
            typer.echo(format_result(result))
        failed = any(result.outcome is Outcome.FAILED for result in results)

    try:
        overrides = {dataset_of(from_snapshot): from_snapshot} if from_snapshot else {}
        summary = run_load(session_factory, overrides, force=reload)
    except LoadError as exc:
        typer.echo(f"carga: FALHOU: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(format_summary(summary))
    if failed:
        raise typer.Exit(code=1)


def _thousands(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def format_summary(summary: LoadSummary | None) -> str:
    if summary is None:
        return "carga: nenhum snapshot novo"
    parts = [
        f"{_thousands(summary.cards)} cartas",
        f"{_thousands(summary.printings)} impressões",
        f"{_thousands(summary.rulings)} rulings",
        f"{_thousands(summary.tags)} tags com {_thousands(summary.taggings)} marcações",
        f"{_thousands(summary.migrations_applied)} migrações aplicadas",
    ]
    if summary.printings_skipped:
        parts.append(f"{_thousands(summary.printings_skipped)} impressões sem carta ignoradas")
    return f"carga: {', '.join(parts)}, em {summary.seconds:.0f} s"


def format_result(result: DatasetResult) -> str:
    label = f"{result.source}/{result.dataset}"
    when = f" ({result.updated_at:%Y-%m-%d %H:%M} UTC)" if result.updated_at else ""
    if result.outcome is Outcome.FAILED:
        return f"{label}: FALHOU: {result.detail}"
    if result.outcome is Outcome.UNCHANGED:
        status = "sem novidade"
    elif result.size_bytes is not None:
        status = f"baixado, {result.size_bytes / 1_000_000:.1f} MB".replace(".", ",")
    else:
        status = "atualizado"
    extra = f", {result.detail}" if result.detail else ""
    return f"{label}: {status}{extra}{when}"


@app.command()
def enrich() -> None:
    """Extrai mecânicas, funções e tags das cartas alteradas."""
    _not_implemented(4)


@app.command()
def index() -> None:
    """Gera embeddings e índice de busca das cartas alteradas."""
    _not_implemented(5)


@app.command()
def build(
    idea: Annotated[str, typer.Argument(help="A ideia do deck em texto livre.")],
    out: Annotated[Path, typer.Option(help="Pasta onde gravar deck.txt e deck.md.")] = Path(
        "decks"
    ),
) -> None:
    """Monta um deck a partir de uma ideia."""
    _not_implemented(7)


@app.command()
def validate(
    decklist: Annotated[Path, typer.Argument(help="Lista no formato da LigaMagic.")],
    commander: Annotated[str, typer.Option(help="Nome do comandante.")],
) -> None:
    """Valida uma lista de deck pelas regras do Commander."""
    _not_implemented(3)


@app.command()
def review() -> None:
    """Revisa as anotações em que a regex e o LLM divergem."""
    _not_implemented(4)
