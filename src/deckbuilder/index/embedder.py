"""D8: embeddings locais atrás da interface `Embedder`."""

from collections.abc import Sequence
from typing import Any, Protocol

# (prefixo da consulta, prefixo do documento) que cada modelo espera.
PREFIXES: dict[str, tuple[str, str]] = {
    "BAAI/bge-base-en-v1.5": ("Represent this sentence for searching relevant passages: ", ""),
    "intfloat/multilingual-e5-base": ("query: ", "passage: "),
}


class Embedder(Protocol):
    name: str

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class SentenceTransformerEmbedder:
    """Modelo do `sentence-transformers`, carregado só no primeiro uso."""

    def __init__(self, name: str, batch_size: int = 32) -> None:
        self.name = name
        self.batch_size = batch_size
        self._model: Any = None

    def _encode(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.name)
        vectors = self._model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [[float(value) for value in vector] for vector in vectors]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        prefix = PREFIXES.get(self.name, ("", ""))[1]
        return self._encode([prefix + text for text in texts])

    def embed_query(self, text: str) -> list[float]:
        prefix = PREFIXES.get(self.name, ("", ""))[0]
        return self._encode([prefix + text])[0]
