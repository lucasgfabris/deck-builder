import io
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from sqlalchemy import exists, select
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder import __version__
from deckbuilder.builder.explain import entries, render_markdown
from deckbuilder.builder.pipeline import BuildError
from deckbuilder.builder.service import Options, build_deck, write_deck
from deckbuilder.config import get_settings
from deckbuilder.db.migrate import upgrade_schema
from deckbuilder.db.models import Card
from deckbuilder.db.session import get_sessionmaker
from deckbuilder.desktop import deck_folder, desktop_dir
from deckbuilder.enrich.ontology import OntologyError, load_ontology
from deckbuilder.enrich.service import (
    enrich_is_current,
    ensure_enriched,
    ontology_fingerprint,
    untranslated_tribes,
)
from deckbuilder.export import ligamagic
from deckbuilder.ingest.http import RateLimitedClient
from deckbuilder.ingest.results import DatasetResult, Outcome
from deckbuilder.ingest.service import run_ingest
from deckbuilder.normalize.loader import LoadSummary
from deckbuilder.normalize.service import LoadError, dataset_of, run_load
from deckbuilder.rules.ruleset import RulesetError
from deckbuilder.synergy.combos import sync_combos

app = typer.Typer(
    help="Monta decks Commander a partir de uma ideia em linguagem natural.",
    no_args_is_help=True,
)


def _utf8_output() -> None:
    # Console do Windows em pipe usa cp1252; a saída tem acentos.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")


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
    _utf8_output()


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
    """Baixa os dados novos do Scryfall e dos combos e recalcula funções e temas das cartas."""
    session_factory = get_sessionmaker()
    _upgrade(session_factory, typer.echo)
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
    combos = sync_combos(session_factory, force=summary is not None)
    if combos is not None:
        typer.echo(f"combos: {_thousands(combos)} carregados do Commander Spellbook")
    enriched = _enrich(session_factory, force=summary is not None)
    if enriched is not None:
        typer.echo(enriched)
    with session_factory() as session:
        missing = untranslated_tribes(session, load_ontology(get_settings().ontology_dir))
    if missing:
        typer.echo(
            f"aviso: tribos sem nome em português ({', '.join(missing)}); rode "
            "`uv run python scripts/tribe_names_pt.py` e acrescente em config/ontology/themes.yaml",
            err=True,
        )
    if failed:
        raise typer.Exit(code=1)


def _upgrade(session_factory: sessionmaker[Session], say: Callable[[str], None]) -> None:
    if upgrade_schema(session_factory.kw["bind"]):
        say("estrutura do banco atualizada")


def _enrich(session_factory: sessionmaker[Session], force: bool = False) -> str | None:
    """Recalcula funções e temas se as cartas, a ontologia ou o extrator mudaram."""
    settings = get_settings()
    try:
        ontology = load_ontology(settings.ontology_dir)
    except (OntologyError, ValidationError) as exc:
        typer.echo(f"erro na ontologia: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    summary = ensure_enriched(session_factory, ontology, settings.ontology_dir, force)
    if summary is None:
        return None
    return (
        f"funções e temas: {_thousands(summary.cards)} cartas, "
        f"{_thousands(summary.features)} marcações, em {summary.seconds:.0f} s"
    )


def _prepare(session_factory: sessionmaker[Session], say: Callable[[str], None]) -> None:
    """Antes de montar: banco na última versão, com cartas, e features em dia com o código."""
    _upgrade(session_factory, say)
    with session_factory() as session:
        if not session.scalar(select(exists().select_from(Card))):
            typer.echo(
                "erro: o banco está vazio. Rode `uv run deckbuilder ingest` ou restaure um banco "
                "pronto (docs/banco-pronto.md).",
                err=True,
            )
            raise typer.Exit(code=1)
        current = enrich_is_current(session, ontology_fingerprint(get_settings().ontology_dir))
    if not current:
        say("as regras das cartas mudaram; recalculando funções e temas (cerca de 1 minuto)...")
        say(_enrich(session_factory, force=True) or "")


def _thousands(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def format_summary(summary: LoadSummary | None) -> str:
    if summary is None:
        return "carga: nenhum snapshot novo"
    parts = [
        f"{_thousands(summary.cards)} cartas",
        f"{_thousands(summary.paper_cards)} em papel",
        f"{_thousands(summary.rulings)} rulings",
        f"{_thousands(summary.tags)} tags com {_thousands(summary.taggings)} marcações",
    ]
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


def build(
    idea: Annotated[str, typer.Argument(help="A ideia do deck em texto livre.")] = "",
    commander: Annotated[
        list[str] | None, typer.Option(help="Comandante; repita para um par.")
    ] = None,
    theme: Annotated[
        list[str] | None, typer.Option(help="Tema (ex.: tokens, tribal:Elf, keyword:Trample).")
    ] = None,
    colors: Annotated[str | None, typer.Option(help="Cores: WUB, mardu, C (incolor)...")] = None,
    bracket: Annotated[int | None, typer.Option(help="Bracket de 1 a 5 (padrão 3).")] = None,
    include: Annotated[list[str] | None, typer.Option(help="Carta que deve entrar.")] = None,
    exclude: Annotated[list[str] | None, typer.Option(help="Carta que não pode entrar.")] = None,
    explicar: Annotated[
        bool,
        typer.Option("--explicar", help="Mostra o que foi entendido e por que cada carta entrou."),
    ] = False,
    salvar: Annotated[
        bool, typer.Option("--salvar", help="Salva na Área de Trabalho sem perguntar.")
    ] = False,
    out: Annotated[
        Path | None, typer.Option(help="Grava deck.txt e deck.md nesta pasta, sem perguntar.")
    ] = None,
) -> None:
    """Monta um deck a partir de uma ideia e mostra a lista no formato da LigaMagic."""
    _utf8_output()
    if not (idea.strip() or commander or theme):
        typer.echo("erro: passe uma ideia, --commander ou --theme", err=True)
        raise typer.Exit(code=2)
    settings = get_settings()
    session_factory = get_sessionmaker()
    _prepare(session_factory, lambda line: typer.echo(f"  {line}", err=True))
    options = Options(
        commanders=commander or [],
        themes=theme or [],
        colors=colors,
        bracket=bracket,
        include=include or [],
        exclude=exclude or [],
    )
    try:
        with session_factory() as session:
            result, ontology = build_deck(
                session,
                settings,
                idea,
                options,
                progress=lambda step: typer.echo(f"  {step}...", err=True),
            )
    except (BuildError, RulesetError, OntologyError, ValueError) as exc:
        typer.echo(f"erro: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    # A lista vai para o stdout e o resto para o stderr, para `deck "..." | clip` copiar só a lista.
    if explicar:
        typer.echo(render_markdown(result, ontology))
    else:
        typer.echo(ligamagic.render(entries(result)).replace("\r\n", "\n"), nl=False)
    names = " e ".join(card.name for card in result.commanders)
    themes = (
        ", ".join(
            f"{ontology.theme_label(item.theme)} {item.count}/{item.target}"
            for item in result.coverage
        )
        or "nenhum"
    )
    typer.echo(
        f"\n{names}: {result.size} cartas, bracket {result.spec.bracket} "
        f"(cabe a partir do {result.minimum_bracket}). Temas: {themes}.",
        err=True,
    )
    if result.spec.ignored:
        words = ", ".join(f'"{word}"' for word in result.spec.ignored)
        typer.echo(
            f"  aviso: ignorei {words}: não existe tema, tribo, mecânica ou carta com esse nome.",
            err=True,
        )
    for warning in result.warnings:
        typer.echo(f"  aviso: {warning}", err=True)

    ask = out is None and not salvar and _interactive()
    if salvar or (ask and _confirm("Salvar na Área de Trabalho?")):
        out = out or deck_folder(desktop_dir(), [card.name for card in result.commanders])
    if out is not None:
        text, markdown = write_deck(result, ontology, out)
        typer.echo(f"Gravado em {text} e {markdown}.", err=True)


def _confirm(question: str) -> bool:
    """Sem resposta (entrada fechada, Ctrl+C) vale como não."""
    try:
        return typer.confirm(question, default=False, err=True)
    except (typer.Abort, EOFError):
        typer.echo("", err=True)
        return False


def _interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


deck_app = typer.Typer(add_completion=False)
deck_app.command(help=build.__doc__)(build)
