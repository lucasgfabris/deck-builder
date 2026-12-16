"""Precisão e cobertura da classificação de mecânicas contra os rótulos feitos à mão.

Ajuste as regras olhando `keywords_sample.yaml`; a medida que vale é a da `keywords_holdout.yaml`.

Uso: uv run python eval/keywords.py [sample|holdout]
"""

import sys
from pathlib import Path

import yaml
from sqlalchemy import select

from deckbuilder.config import get_settings
from deckbuilder.db.models import Card
from deckbuilder.db.session import get_sessionmaker
from deckbuilder.enrich.extractor import CONSUMES, GRANT, HAS, keyword_features
from deckbuilder.enrich.ontology import KEYWORD, Strength, load_ontology
from deckbuilder.enrich.service import load_tribes, load_views

ROOT = Path(__file__).resolve().parent


def predicted_labels(features: list) -> set[str]:  # type: ignore[type-arg]
    labels = set()
    for feature in features:
        if feature.strength < Strength.MEDIAN:
            continue
        name = feature.feature
        if name.startswith(HAS):
            labels.add(f"{name.removeprefix(HAS)}:has")
        elif name.startswith(GRANT):
            keyword, scope = name.removeprefix(GRANT).rsplit(":", 1)
            kind = scope if scope in ("team", "equip") else f"tribe:{scope}"
            labels.add(f"{keyword}:{kind}")
        elif name.startswith(KEYWORD) and feature.relation == CONSUMES:
            labels.add(f"{name.removeprefix(KEYWORD)}:payoff")
    return labels


def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "sample"
    with (ROOT / f"keywords_{which}.yaml").open(encoding="utf-8") as fh:
        cards = yaml.safe_load(fh)["cards"]
    ontology = load_ontology(get_settings().ontology_dir)
    with get_sessionmaker()() as session:
        ids = dict(
            session.execute(
                select(Card.name, Card.oracle_id).where(Card.name.in_([c["name"] for c in cards]))
            ).all()
        )
        views = {view.name: view for view in load_views(session, list(ids.values()))}
        tribes = load_tribes(session, ontology)
    hits = extras = misses = 0
    for card in cards:
        expected = set(card["labels"])
        got = predicted_labels(keyword_features(views[card["name"]], ontology.keywords, tribes))
        hits += len(expected & got)
        extras += len(got - expected)
        misses += len(expected - got)
        if got != expected:
            missing, extra = sorted(expected - got), sorted(got - expected)
            print(f"{card['name']}: faltou {missing}, sobrou {extra}")
    precision = hits / max(hits + extras, 1)
    recall = hits / max(hits + misses, 1)
    print(
        f"\n{which}: {len(cards)} cartas, {hits + misses} rótulos. "
        f"Precisão {precision:.0%}, cobertura {recall:.0%} (acertos {hits}, "
        f"sobras {extras}, faltas {misses})."
    )


if __name__ == "__main__":
    main()
