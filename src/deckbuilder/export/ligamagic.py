"""R26 e R27: `deck.txt` para importar na LigaMagic."""

from collections.abc import Sequence
from pathlib import Path

from deckbuilder.export.grouping import DeckEntry, grouped

NEWLINE = "\r\n"


def render(entries: Sequence[DeckEntry]) -> str:
    """Uma carta por linha (`<qtd> <nome>`), grupos separados por uma linha em branco e sem
    cabeçalho, porque a LigaMagic recusa linha de comentário."""
    blocks = [
        NEWLINE.join(f"{entry.quantity} {entry.export_name}" for entry in items)
        for items in grouped(entries).values()
    ]
    return (NEWLINE * 2).join(blocks) + NEWLINE


def write(entries: Sequence[DeckEntry], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(render(entries).encode("utf-8"))
