"""Precisão e recall das funções extraídas contra a amostra rotulada à mão."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from deckbuilder.db.models import Card, CardFeature
from deckbuilder.enrich.extractor import ROLE
from deckbuilder.enrich.ontology import Strength

# Origens comparadas no relatório; uma combinação é a união das origens.
SOURCES: dict[str, tuple[str, ...]] = {
    "regras": ("rules",),
    "tags": ("tags",),
    "regras + tags": ("rules", "tags"),
}


@dataclass(frozen=True)
class Score:
    true_positives: int
    false_positives: int
    false_negatives: int

    @property
    def precision(self) -> float | None:
        found = self.true_positives + self.false_positives
        return self.true_positives / found if found else None

    @property
    def recall(self) -> float | None:
        expected = self.true_positives + self.false_negatives
        return self.true_positives / expected if expected else None


def load_labels(path: Path) -> dict[str, frozenset[str]]:
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return {name: frozenset(roles or ()) for name, roles in data["labels"].items()}


def score(
    labels: Mapping[str, frozenset[str]],
    predicted: Mapping[str, frozenset[str]],
    role: str,
) -> Score:
    tp = fp = fn = 0
    for name, expected in labels.items():
        got = role in predicted.get(name, frozenset())
        want = role in expected
        tp += got and want
        fp += got and not want
        fn += want and not got
    return Score(tp, fp, fn)


def predictions(
    session: Session, names: Iterable[str], sources: tuple[str, ...]
) -> dict[str, frozenset[str]]:
    """Funções por carta, com peso `median` ou mais (R22), somando as origens pedidas."""
    rows = session.execute(
        select(Card.name, CardFeature.feature)
        .join(CardFeature, CardFeature.oracle_id == Card.oracle_id)
        .where(
            Card.name.in_(list(names)),
            CardFeature.relation == ROLE,
            CardFeature.source.in_(sources),
            CardFeature.strength >= int(Strength.MEDIAN),
        )
    ).all()
    found: dict[str, set[str]] = {}
    for name, feature in rows:
        found.setdefault(name, set()).add(feature)
    return {name: frozenset(roles) for name, roles in found.items()}


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.0f}%"


def report(
    session: Session, labels: Mapping[str, frozenset[str]], roles: list[str], sample: str
) -> str:
    present = set(session.scalars(select(Card.name).where(Card.name.in_(list(labels)))))
    missing = sorted(set(labels) - present)
    sources = SOURCES
    by_source = {label: predictions(session, labels, srcs) for label, srcs in sources.items()}

    lines = [f"## {sample}: {len(labels)} cartas"]
    if missing:
        lines += ["", f"Fora da base: {', '.join(missing)}."]
    header = " | ".join(f"{label} P | {label} R" for label in sources)
    lines += ["", f"| Função | Rótulos | {header} |", "|---|---|" + "---|---|" * len(sources)]
    totals = {label: [0, 0, 0] for label in sources}
    for role in roles:
        expected = sum(role in roles_of for roles_of in labels.values())
        cells = []
        for label, predicted in by_source.items():
            result = score(labels, predicted, role)
            cells += [_pct(result.precision), _pct(result.recall)]
            for i, value in enumerate(
                (result.true_positives, result.false_positives, result.false_negatives)
            ):
                totals[label][i] += value
        lines.append(f"| {role} | {expected} | {' | '.join(cells)} |")
    total_cells = []
    for tp, fp, fn in totals.values():
        overall = Score(tp, fp, fn)
        total_cells += [_pct(overall.precision), _pct(overall.recall)]
    lines.append(f"| **todas** | | {' | '.join(total_cells)} |")

    best = by_source["regras + tags"]
    lines += ["", "Erros de regras + tags:", ""]
    for name in sorted(labels):
        got, want = best.get(name, frozenset()), labels[name]
        extra, lacking = sorted(got - want), sorted(want - got)
        if extra or lacking:
            parts = ([f"sobra {', '.join(extra)}"] if extra else []) + (
                [f"falta {', '.join(lacking)}"] if lacking else []
            )
            lines.append(f"- {name}: {'; '.join(parts)}")
    return "\n".join(lines) + "\n"
