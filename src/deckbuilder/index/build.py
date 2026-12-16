"""Gera o índice lexical e os embeddings das cartas do pool que mudaram (R6)."""

import hashlib
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import bindparam, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.base import table_of
from deckbuilder.db.models import Card, CardEmbedding, CardSearch
from deckbuilder.enrich.features import effective_features
from deckbuilder.enrich.ontology import Ontology
from deckbuilder.enrich.service import load_views
from deckbuilder.index.document import (
    CANONICAL,
    FUNCTIONAL,
    canonical_document,
    functional_document,
)
from deckbuilder.index.embedder import Embedder
from deckbuilder.normalize.loader import batched

EMBED_BATCH = 256


@dataclass(frozen=True)
class IndexSummary:
    cards: int
    embedded: int
    removed: int
    seconds: float


@dataclass(frozen=True)
class Document:
    oracle_id: uuid.UUID
    kind: str
    text: str
    content_hash: str


def document_hash(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()


def build_documents(
    session: Session, ontology: Ontology, model: str
) -> tuple[list[Document], dict[uuid.UUID, str]]:
    """Documentos de todo o pool e, por carta, o texto do índice lexical."""
    views = load_views(session)
    ids = [view.oracle_id for view in views]
    heads: dict[uuid.UUID, tuple[str, str, float]] = {}
    features: dict[uuid.UUID, set[tuple[str, str]]] = {}
    for chunk in batched(ids, 5000):
        for oracle_id, type_line, mana_cost, cmc in session.execute(
            select(Card.oracle_id, Card.type_line, Card.mana_cost, Card.cmc).where(
                Card.oracle_id.in_(chunk)
            )
        ):
            heads[oracle_id] = (type_line, mana_cost, float(cmc))
        features.update(effective_features(session, chunk))

    documents: list[Document] = []
    lexical: dict[uuid.UUID, str] = {}
    for view in views:
        canonical = canonical_document(view, *heads[view.oracle_id])
        lexical[view.oracle_id] = f"{view.name}\n{canonical}"
        texts = {
            CANONICAL: canonical,
            FUNCTIONAL: functional_document(features.get(view.oracle_id, set()), ontology),
        }
        documents += [
            Document(view.oracle_id, kind, text, document_hash(model, text))
            for kind, text in texts.items()
            if text
        ]
    return documents, lexical


def _save_lexical(session: Session, lexical: dict[uuid.UUID, str]) -> None:
    session.execute(delete(CardSearch))
    statement = insert(table_of(CardSearch)).values(
        oracle_id=bindparam("oracle_id"),
        search_tsv=func.to_tsvector("english", bindparam("content")),
    )
    for chunk in batched(lexical.items()):
        session.execute(
            statement, [{"oracle_id": key, "content": content} for key, content in chunk]
        )


def run_index(
    session_factory: sessionmaker[Session],
    ontology: Ontology,
    embedder: Embedder,
    progress: Callable[[int, int], None] | None = None,
) -> IndexSummary:
    """Grava por lote, então uma execução interrompida continua de onde parou."""
    started = time.monotonic()
    with session_factory.begin() as session:
        documents, lexical = build_documents(session, ontology, embedder.name)
        _save_lexical(session, lexical)
        stored = {
            (oracle_id, kind): content_hash
            for oracle_id, kind, content_hash in session.execute(
                select(CardEmbedding.oracle_id, CardEmbedding.kind, CardEmbedding.content_hash)
            )
        }
        wanted = {(doc.oracle_id, doc.kind) for doc in documents}
        stale = [key for key in stored if key not in wanted]
        for oracle_id, kind in stale:
            session.execute(
                delete(CardEmbedding).where(
                    CardEmbedding.oracle_id == oracle_id, CardEmbedding.kind == kind
                )
            )

    # Ordenar por tamanho deixa cada lote com textos parecidos e gasta menos padding.
    pending = sorted(
        (doc for doc in documents if stored.get((doc.oracle_id, doc.kind)) != doc.content_hash),
        key=lambda doc: len(doc.text),
    )
    done = 0
    for chunk in batched(pending, EMBED_BATCH):
        vectors = embedder.embed_documents([doc.text for doc in chunk])
        statement = insert(table_of(CardEmbedding))
        statement = statement.on_conflict_do_update(
            index_elements=["oracle_id", "kind"],
            set_={name: statement.excluded[name] for name in ("model", "content_hash", "vector")},
        )
        with session_factory.begin() as session:
            session.execute(
                statement,
                [
                    {
                        "oracle_id": doc.oracle_id,
                        "kind": doc.kind,
                        "model": embedder.name,
                        "content_hash": doc.content_hash,
                        "vector": vector,
                    }
                    for doc, vector in zip(chunk, vectors, strict=True)
                ],
            )
        done += len(chunk)
        if progress:
            progress(done, len(pending))
    return IndexSummary(len(lexical), done, len(stale), time.monotonic() - started)
