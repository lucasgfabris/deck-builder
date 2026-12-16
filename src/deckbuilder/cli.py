import io
import sys
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from deckbuilder import __version__
from deckbuilder.builder.pipeline import BuildError
from deckbuilder.builder.service import Options, build_deck, write_deck
from deckbuilder.config import get_settings
from deckbuilder.db.session import get_sessionmaker
from deckbuilder.enrich.ontology import OntologyError, load_ontology
from deckbuilder.enrich.service import run_extraction
from deckbuilder.index.build import run_index
from deckbuilder.index.embedder import SentenceTransformerEmbedder
from deckbuilder.ingest.http import RateLimitedClient
from deckbuilder.ingest.results import DatasetResult, Outcome
from deckbuilder.ingest.service import run_ingest
from deckbuilder.normalize.loader import LoadSummary
from deckbuilder.normalize.service import LoadError, dataset_of, run_load
from deckbuilder.rules.decklist import DecklistError, parse_decklist
from deckbuilder.rules.ruleset import Ruleset, RulesetError, active_ruleset
from deckbuilder.rules.service import ValidationReport, validate_decklist
from deckbuilder.synergy.combos import sync_combos

app = typer.Typer(
    help="Monta decks Commander a partir de uma ideia em linguagem natural.",
    no_args_is_help=True,
)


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
    # Console do Windows em pipe usa cp1252; a saída tem acentos.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")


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
    combos = sync_combos(session_factory, force=summary is not None)
    if combos is not None:
        typer.echo(f"combos: {_thousands(combos)} carregados do Commander Spellbook")
    if failed:
        raise typer.Exit(code=1)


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


@app.command()
def enrich() -> None:
    """Extrai funções e temas das cartas pela ontologia (regras de texto e Oracle Tags)."""
    try:
        ontology = load_ontology(get_settings().ontology_dir)
    except (OntologyError, ValidationError) as exc:
        typer.echo(f"erro na ontologia: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    summary = run_extraction(get_sessionmaker(), ontology)
    typer.echo(
        f"enrich: {_thousands(summary.cards)} cartas, "
        f"{_thousands(summary.features)} funções e temas, em {summary.seconds:.0f} s"
    )


@app.command()
def index() -> None:
    """Gera embeddings e índice de busca das cartas alteradas."""
    settings = get_settings()
    ontology = load_ontology(settings.ontology_dir)
    summary = run_index(
        get_sessionmaker(),
        ontology,
        SentenceTransformerEmbedder(settings.embedding_model),
        progress=lambda done, total: typer.echo(f"  {done}/{total} documentos", err=True),
    )
    typer.echo(
        f"index: {_thousands(summary.cards)} cartas, {_thousands(summary.embedded)} documentos "
        f"novos, {_thousands(summary.removed)} removidos, em {summary.seconds:.0f} s"
    )


@app.command()
def build(
    idea: Annotated[str, typer.Argument(help="A ideia do deck em texto livre.")] = "",
    out: Annotated[Path, typer.Option(help="Pasta onde gravar deck.txt e deck.md.")] = Path(
        "decks"
    ),
    commander: Annotated[
        list[str] | None, typer.Option(help="Comandante; repita para um par.")
    ] = None,
    theme: Annotated[
        list[str] | None, typer.Option(help="Tema da ontologia (ex.: tokens, tribal:Elf).")
    ] = None,
    colors: Annotated[str | None, typer.Option(help="Cores: WUB, mardu, C (incolor)...")] = None,
    bracket: Annotated[int | None, typer.Option(help="Bracket de 1 a 5 (padrão 3).")] = None,
    include: Annotated[list[str] | None, typer.Option(help="Carta que deve entrar.")] = None,
    exclude: Annotated[list[str] | None, typer.Option(help="Carta que não pode entrar.")] = None,
    semantic: Annotated[
        bool, typer.Option(help="Usa a busca semântica local (carrega o modelo de embeddings).")
    ] = True,
) -> None:
    """Monta um deck a partir de uma ideia."""
    if not (idea.strip() or commander or theme):
        typer.echo("erro: passe uma ideia, --commander ou --theme", err=True)
        raise typer.Exit(code=2)
    settings = get_settings()
    options = Options(
        commanders=commander or [],
        themes=theme or [],
        colors=colors,
        bracket=bracket,
        include=include or [],
        exclude=exclude or [],
    )
    embedder = SentenceTransformerEmbedder(settings.embedding_model) if semantic else None
    try:
        with get_sessionmaker()() as session:
            result, ontology = build_deck(
                session,
                settings,
                idea,
                options,
                embedder,
                progress=lambda step: typer.echo(f"  {step}...", err=True),
            )
    except (BuildError, RulesetError, OntologyError, ValueError) as exc:
        typer.echo(f"erro: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    text, markdown = write_deck(result, ontology, out)
    names = " e ".join(card.name for card in result.commanders)
    typer.echo(
        f"{names}: {result.size} cartas, bracket {result.spec.bracket} "
        f"(cabe a partir do {result.minimum_bracket})."
    )
    for warning in result.warnings:
        typer.echo(f"  aviso: {warning}")
    typer.echo(f"Gravado em {text} e {markdown}.")


@app.command()
def validate(
    decklist: Annotated[
        Path,
        typer.Argument(help="Lista no formato da LigaMagic.", exists=True, dir_okay=False),
    ],
    commander: Annotated[
        list[str], typer.Option(help="Nome do comandante; repita para um par de comandantes.")
    ],
    companion: Annotated[str | None, typer.Option(help="Nome do companion.")] = None,
    bracket: Annotated[
        int | None, typer.Option(help="Confere os limites deste bracket (1 a 5).")
    ] = None,
) -> None:
    """Valida uma lista de deck pelas regras do Commander."""
    try:
        lines = parse_decklist(decklist.read_text(encoding="utf-8-sig"))
        ruleset = active_ruleset(get_settings().rulesets_dir)
        with get_sessionmaker()() as session:
            report = validate_decklist(
                session, lines, commander, ruleset, companion=companion, bracket=bracket
            )
    except (DecklistError, RulesetError) as exc:
        typer.echo(f"erro: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(format_report(report, ruleset))
    if not report.valid:
        raise typer.Exit(code=1)


def _names(names: list[str]) -> str:
    return f"{len(names)} ({', '.join(names)})" if names else "0"


def format_report(report: ValidationReport, ruleset: Ruleset) -> str:
    found = report.bracket_report
    minimum = report.minimum_bracket
    combos = (
        "não avaliados (rode `deckbuilder ingest`)"
        if found.two_card_combos is None
        else _names(found.two_card_combos)
    )
    lines = [
        f"Ruleset {report.ruleset_version}, {report.deck.size} cartas.",
        f"Bracket: cabe a partir do {minimum} ({ruleset.limits(minimum).name}).",
        f"  Game Changers: {_names(found.game_changers)}",
        f"  fast mana: {_names(found.fast_mana)}",
        f"  turnos extras: {_names(found.extra_turns)}",
        f"  destruição em massa de terrenos: {_names(found.mass_land_denial)}",
        f"  combos de duas cartas: {combos}",
    ]
    if report.valid:
        checked = f", bracket {report.bracket}" if report.bracket is not None else ""
        lines.append(f"VÁLIDO{checked}.")
    else:
        count = len(report.violations)
        lines.append(f"INVÁLIDO, {count} {'problema' if count == 1 else 'problemas'}:")
        lines += [f"  {violation}" for violation in report.violations]
    return "\n".join(lines)
