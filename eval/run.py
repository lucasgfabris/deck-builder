"""Etapa 8: monta os decks de `eval/prompts_golden.yaml` e mede cada um.

Mede validade (validador próprio e, com --scrollrack, o Scrollrack), cotas de função, densidade
de sinergia (pares fornece/consome por carta), curva, bracket, o que a ideia pedia e tempo.
Grava o relatório em `eval/reports/<data>.md` e os decks em `eval/decks/<id>/`.

Uso: uv run python eval/run.py [--scrollrack] [--no-semantic] [--only <id>]
"""

import argparse
import sys
import time
from dataclasses import dataclass
from datetime import date
from itertools import combinations
from pathlib import Path
from typing import Any

import yaml

from deckbuilder.builder.explain import entries
from deckbuilder.builder.pipeline import BuildError, BuildResult
from deckbuilder.builder.service import Options, build_deck, write_deck
from deckbuilder.config import get_settings
from deckbuilder.db.session import get_sessionmaker
from deckbuilder.export.ligamagic import render
from deckbuilder.external.scrollrack import validate_commander
from deckbuilder.index.embedder import Embedder, SentenceTransformerEmbedder
from deckbuilder.ingest.http import RateLimitedClient
from deckbuilder.normalize.colors import to_mask
from deckbuilder.rules.decklist import parse_decklist
from deckbuilder.rules.ruleset import active_ruleset
from deckbuilder.rules.service import validate_decklist
from deckbuilder.synergy.graph import shared_themes

ROOT = Path(__file__).resolve().parent


@dataclass
class Row:
    id: str
    commander: str = ""
    valid: bool = False
    scrollrack: str = "—"
    problems: str = ""
    quotas: str = ""
    synergy: float = 0.0
    average_mv: float = 0.0
    bracket: str = ""
    expected: str = ""
    seconds: float = 0.0


def synergy_density(result: BuildResult) -> float:
    """Pares de cartas (sem terrenos) com fornece/consome em comum, por carta."""
    cards = [*result.commanders, *result.spells]
    pairs = sum(1 for a, b in combinations(cards, 2) if shared_themes(a.themes, b.themes))
    return pairs / len(cards) if cards else 0.0


def check_expected(result: BuildResult, expect: dict[str, Any]) -> list[str]:
    misses = []
    if "commander" in expect and expect["commander"] not in {c.name for c in result.commanders}:
        misses.append(f"comandante {expect['commander']}")
    if "colors" in expect and result.identity != to_mask(expect["colors"]):
        misses.append(f"cores {expect['colors'] or 'incolor'}")
    wanted = {item.theme for item in result.spec.themes}
    misses += [f"tema {theme}" for theme in expect.get("themes", []) if theme not in wanted]
    if "bracket" in expect and result.spec.bracket != expect["bracket"]:
        misses.append(f"bracket {expect['bracket']}")
    return misses


def evaluate(prompt: dict[str, Any], embedder: Embedder | None, scrollrack: bool, out: Path) -> Row:
    settings = get_settings()
    row = Row(prompt["id"])
    started = time.monotonic()
    with get_sessionmaker()() as session:
        try:
            result, ontology = build_deck(session, settings, prompt["idea"], Options(), embedder)
        except BuildError as exc:
            row.problems = f"não montou: {exc}"
            row.seconds = time.monotonic() - started
            return row
        row.seconds = time.monotonic() - started
        write_deck(result, ontology, out / prompt["id"])
        text = render(entries(result))
        commanders = [card.name for card in result.commanders]
        ruleset = active_ruleset(settings.rulesets_dir)
        report = validate_decklist(
            session, parse_decklist(text), commanders, ruleset, bracket=result.spec.bracket
        )
    row.commander = " + ".join(commanders)
    row.valid = report.valid and result.size == 100
    row.problems = "; ".join(str(v) for v in report.violations[:3])
    met = [
        role for role, quota in result.quotas.items() if result.role_counts.get(role, 0) >= quota
    ]
    row.quotas = f"{len(met)}/{len(result.quotas)}"
    row.synergy = synergy_density(result)
    row.average_mv = sum(c.card.cmc for c in result.spells) / max(len(result.spells), 1)
    ok = result.minimum_bracket <= result.spec.bracket
    row.bracket = f"{result.spec.bracket} (mín. {result.minimum_bracket}){'' if ok else ' ✗'}"
    misses = check_expected(result, prompt.get("expect", {}))
    row.expected = "ok" if not misses else "falta " + ", ".join(misses)
    if scrollrack:
        exported = [
            card.front_name if card.layout != "split" else card.name for card in result.commanders
        ]
        main = [
            (line.quantity, line.name) for line in parse_decklist(text) if line.name not in exported
        ]
        with RateLimitedClient() as client:
            answer = validate_commander(client, exported, main)
        row.scrollrack = "válido" if answer.valid else "; ".join(answer.errors[:2])
    return row


def markdown(rows: list[Row], semantic: bool) -> str:
    valid = sum(row.valid for row in rows)
    expected = sum(row.expected == "ok" for row in rows)
    built = [row for row in rows if row.commander]
    synergy = sum(row.synergy for row in built) / max(len(built), 1)
    lines = [
        f"# Avaliação do construtor, {date.today():%Y-%m-%d}",
        "",
        f"{len(rows)} ideias de `eval/prompts_golden.yaml`. Busca semântica: "
        f"{'ligada' if semantic else 'desligada'}. Decks em `eval/decks/<id>/`.",
        "",
        f"- Válidos: {valid}/{len(rows)}",
        f"- Com o que a ideia pedia: {expected}/{len(rows)}",
        f"- Sinergia média: {synergy:.1f} pares por carta",
        f"- Tempo médio: {sum(r.seconds for r in rows) / max(len(rows), 1):.0f} s por deck",
        "",
        "Sinergia: pares de cartas (sem terrenos) em que uma fornece um tema que a outra "
        "consome, divididos pelo número de cartas.",
        "",
        "| Ideia | Comandante | Válido | Scrollrack | Cotas | Sinergia | MV médio | Bracket "
        "| Pedido | Tempo |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        valid_cell = "sim" if row.valid else f"não: {row.problems}"
        lines.append(
            f"| {row.id} | {row.commander or '—'} | {valid_cell} | {row.scrollrack} | {row.quotas} "
            f"| {row.synergy:.1f} | {row.average_mv:.2f} | {row.bracket} | {row.expected} "
            f"| {row.seconds:.0f} s |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scrollrack", action="store_true")
    parser.add_argument("--no-semantic", action="store_true")
    parser.add_argument("--only")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    with (ROOT / "prompts_golden.yaml").open(encoding="utf-8") as fh:
        prompts = yaml.safe_load(fh)["prompts"]
    if args.only:
        prompts = [prompt for prompt in prompts if prompt["id"] == args.only]
    settings = get_settings()
    embedder = None if args.no_semantic else SentenceTransformerEmbedder(settings.embedding_model)
    rows = []
    for prompt in prompts:
        row = evaluate(prompt, embedder, args.scrollrack, ROOT / "decks")
        print(f"{row.id}: {row.commander or row.problems} ({row.seconds:.0f} s)", file=sys.stderr)
        rows.append(row)
    report = markdown(rows, embedder is not None)
    path = args.out or ROOT / "reports" / f"{date.today():%Y-%m-%d}-construtor.md"
    path.write_text(report, encoding="utf-8", newline="\n")
    print(report)
    return 0 if all(row.valid for row in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
