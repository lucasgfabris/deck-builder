"""Etapa 5: recall@20 da busca em `eval/queries_golden.yaml`, comparando modelos de embedding.

Para medir vários modelos sem reindexar o pool todo em CPU, cada modelo indexa só uma
amostra: as cartas esperadas e as `--distractors` mais populares do pool. Na amostra, compara
a busca lexical sozinha, a vetorial sozinha e a híbrida (RRF), como em `CardIndex.search`.

Uso: uv run python eval/search.py [--models a,b] [--distractors 3000]
"""

import argparse
import math
import sys
import time
import uuid
from datetime import date
from pathlib import Path

import yaml
from sqlalchemy import select

from deckbuilder.config import get_settings
from deckbuilder.db.models import Card
from deckbuilder.db.session import get_sessionmaker
from deckbuilder.enrich.features import effective_features
from deckbuilder.enrich.ontology import load_ontology
from deckbuilder.enrich.service import load_views, pool_filter
from deckbuilder.index.document import canonical_document, functional_document
from deckbuilder.index.embedder import SentenceTransformerEmbedder
from deckbuilder.index.search import CardIndex, SearchFilters, fuse
from deckbuilder.rules.cards import resolve_names

ROOT = Path(__file__).resolve().parent
K = 20
DEFAULT_MODELS = "intfloat/multilingual-e5-base,BAAI/bge-base-en-v1.5"


def cosine_rank(query: list[float], vectors: dict[uuid.UUID, list[float]]) -> list[uuid.UUID]:
    def score(item: tuple[uuid.UUID, list[float]]) -> tuple[float, str]:
        dot = sum(a * b for a, b in zip(query, item[1], strict=True))
        return (-dot, str(item[0]))

    return [oracle_id for oracle_id, _ in sorted(vectors.items(), key=score)]


def recall(ranking: list[uuid.UUID], expected: set[uuid.UUID]) -> float:
    return len(set(ranking[:K]) & expected) / len(expected) if expected else math.nan


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", default=DEFAULT_MODELS)
    parser.add_argument("--distractors", type=int, default=3000)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    settings = get_settings()
    ontology = load_ontology(settings.ontology_dir)
    with (ROOT / "queries_golden.yaml").open(encoding="utf-8") as fh:
        queries = yaml.safe_load(fh)["queries"]

    with get_sessionmaker()() as session:
        names = sorted({name for query in queries for name in query["expected"]})
        resolved = resolve_names(session, names)
        missing = [name for name in names if name not in resolved]
        popular = list(
            session.scalars(
                select(Card.oracle_id)
                .where(*pool_filter())
                .order_by(Card.edhrec_rank.asc().nulls_last(), Card.oracle_id)
                .limit(args.distractors)
            )
        )
        sample = sorted(set(popular) | set(resolved.values()), key=str)
        views = load_views(session, sample)
        heads = {
            row.oracle_id: (row.type_line, row.mana_cost, float(row.cmc))
            for row in session.execute(
                select(Card.oracle_id, Card.type_line, Card.mana_cost, Card.cmc).where(
                    Card.oracle_id.in_(sample)
                )
            )
        }
        features = effective_features(session, sample)
        index = CardIndex(session, None)
        lexical = {
            query["query"]: [
                oracle_id
                for oracle_id in index.lexical(query["query"], SearchFilters(), depth=2000)
                if oracle_id in set(sample)
            ]
            for query in queries
        }

    canonical = {v.oracle_id: canonical_document(v, *heads[v.oracle_id]) for v in views}
    functional = {
        v.oracle_id: text
        for v in views
        if (text := functional_document(features.get(v.oracle_id, set()), ontology))
    }
    expected_by_query = [
        (query["query"], {resolved[name] for name in query["expected"] if name in resolved})
        for query in queries
    ]
    results: dict[str, dict[str, float]] = {
        "lexical": {
            "recall": sum(recall(lexical[q], e) for q, e in expected_by_query)
            / len(expected_by_query)
        }
    }
    for model in args.models.split(","):
        started = time.monotonic()
        embedder = SentenceTransformerEmbedder(model)
        ids_c, ids_f = list(canonical), list(functional)
        vec_c = dict(
            zip(ids_c, embedder.embed_documents([canonical[i] for i in ids_c]), strict=True)
        )
        vec_f = dict(
            zip(ids_f, embedder.embed_documents([functional[i] for i in ids_f]), strict=True)
        )
        vector_total = hybrid_total = 0.0
        for query, expected in expected_by_query:
            q = embedder.embed_query(query)
            rank_c, rank_f = cosine_rank(q, vec_c), cosine_rank(q, vec_f)
            vector = [hit.oracle_id for hit in fuse([rank_c[:200], rank_f[:200]])]
            hybrid = [
                hit.oracle_id for hit in fuse([lexical[query][:200], rank_c[:200], rank_f[:200]])
            ]
            vector_total += recall(vector, expected)
            hybrid_total += recall(hybrid, expected)
        results[model] = {
            "vector": vector_total / len(expected_by_query),
            "hybrid": hybrid_total / len(expected_by_query),
            "seconds": time.monotonic() - started,
        }
        print(f"{model}: {results[model]}", file=sys.stderr)

    lines = [
        f"# Avaliação da busca, {date.today():%Y-%m-%d}",
        "",
        f"{len(queries)} consultas de `eval/queries_golden.yaml`, recall@{K}. Amostra de "
        f"{len(sample)} cartas: as esperadas e as {args.distractors} mais populares do pool.",
    ]
    if missing:
        lines += ["", f"Fora da base: {', '.join(missing)}."]
    lines += [
        "",
        f"Só lexical (`tsvector`): {results['lexical']['recall'] * 100:.0f}%.",
        "",
        "| Modelo | Vetorial | Híbrida (RRF) | Tempo da amostra |",
        "|---|---|---|---|",
    ]
    for model, found in results.items():
        if model != "lexical":
            lines.append(
                f"| `{model}` | {found['vector'] * 100:.0f}% | {found['hybrid'] * 100:.0f}% "
                f"| {found['seconds']:.0f} s |"
            )
    report = "\n".join(lines) + "\n"
    path = args.out or ROOT / "reports" / f"{date.today():%Y-%m-%d}-busca.md"
    path.write_text(report, encoding="utf-8", newline="\n")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
