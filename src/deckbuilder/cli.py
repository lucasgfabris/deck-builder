from pathlib import Path
from typing import Annotated

import typer

from deckbuilder import __version__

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
        Path | None, typer.Option(help="Reconstrói a base a partir de um snapshot salvo.")
    ] = None,
) -> None:
    """Baixa os dados novos do Scryfall e do Commander Spellbook."""
    _not_implemented(1)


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
