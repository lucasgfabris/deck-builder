"""Monta o deck a partir dos parâmetros da CLI e grava `deck.txt` e `deck.md`."""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from deckbuilder.builder.archetype import load_archetypes
from deckbuilder.builder.explain import entries, render_markdown
from deckbuilder.builder.intent import NameBook, load_tag_terms, parse_color_option, parse_idea
from deckbuilder.builder.pipeline import Builder, BuildResult
from deckbuilder.builder.spec import DeckSpec, ThemeWeight
from deckbuilder.config import Settings
from deckbuilder.enrich.ontology import Ontology, load_ontology
from deckbuilder.enrich.service import load_tribes
from deckbuilder.export import ligamagic
from deckbuilder.rules.ruleset import active_ruleset


@dataclass
class Options:
    """Opções da CLI; têm precedência sobre o que foi lido na ideia (R20)."""

    commanders: list[str] = field(default_factory=list)
    themes: list[str] = field(default_factory=list)
    colors: str | None = None
    bracket: int | None = None
    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)


def make_spec(
    session: Session,
    idea: str,
    options: Options,
    ontology: Ontology,
    default_bracket: int,
) -> DeckSpec:
    tribes = sorted(set(load_tribes(session, ontology).names.values()))
    tag_terms = load_tag_terms(session)
    spec = parse_idea(idea, ontology, tribes, NameBook.load(session), default_bracket, tag_terms)
    if options.commanders:
        spec.commanders = list(options.commanders)
    if options.themes:
        known = (
            set(ontology.themes)
            | {f"tribal:{tribe}" for tribe in tribes}
            | {f"keyword:{name}" for name in ontology.keywords}
            | {"tribal:*"}
            | {f"tag:{slug}" for slug in tag_terms.values()}
        )
        unknown = [theme for theme in options.themes if theme not in known]
        if unknown:
            raise ValueError(f"tema desconhecido: {', '.join(unknown)}")
        spec.themes = [ThemeWeight(theme=theme) for theme in options.themes]
    if options.colors:
        spec.colors = parse_color_option(options.colors)
        spec.color_count = None
    if options.bracket is not None:
        spec.bracket = options.bracket
    spec.include = list(dict.fromkeys([*spec.include, *options.include]))
    spec.exclude = list(dict.fromkeys([*spec.exclude, *options.exclude]))
    if not spec.understood():
        raise NotUnderstoodError(not_understood_message(spec))
    return spec


class NotUnderstoodError(ValueError):
    """A ideia não pediu nada que exista: melhor dizer isso do que montar um deck qualquer."""


def not_understood_message(spec: DeckSpec) -> str:
    words = ", ".join(f'"{word}"' for word in spec.ignored)
    first = (
        f"não reconheci nada nesta ideia: {words}. Não existe tema, tribo, mecânica ou carta "
        "com esse nome no Commander."
        if words
        else "não reconheci nada nesta ideia."
    )
    return (
        f'{first}\nTente algo como "deck de pássaros", "goblins com trample" ou o nome de '
        "um comandante."
    )


def build_deck(
    session: Session,
    settings: Settings,
    idea: str,
    options: Options,
    progress: Callable[[str], None] | None = None,
) -> tuple[BuildResult, Ontology]:
    ontology = load_ontology(settings.ontology_dir)
    ruleset = active_ruleset(settings.rulesets_dir)
    spec = make_spec(session, idea, options, ontology, ruleset.default_bracket)
    builder = Builder(
        session, ontology, load_archetypes(settings.archetypes_dir), ruleset, progress
    )
    return builder.build(spec), ontology


def write_deck(result: BuildResult, ontology: Ontology, out: Path) -> tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    text, markdown = out / "deck.txt", out / "deck.md"
    ligamagic.write(entries(result), text)
    markdown.write_text(render_markdown(result, ontology), encoding="utf-8", newline="\n")
    return text, markdown
