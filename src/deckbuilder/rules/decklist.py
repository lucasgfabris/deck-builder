import re
from dataclasses import dataclass


class DecklistError(ValueError):
    pass


@dataclass(frozen=True)
class DeckLine:
    quantity: int
    name: str
    line_number: int


_QUANTITY = re.compile(r"^(?P<qty>\d+)\s*[xX]?\s+(?P<name>.+)$")
# Marcas de edição aceitas pela LigaMagic: "[DOM] Optar", "Optar [DOM]", "Optar (DOM) 60".
_SET_PREFIX = re.compile(r"^\[[^\]]+\]\s*")
_SET_SUFFIX = re.compile(r"\s*(?:\[[^\]]+\]|\([A-Za-z0-9]+\)(?:\s+\S+)?)$")


def parse_decklist(text: str) -> list[DeckLine]:
    """Lista em texto (`<qtd> <nome>`, uma carta por linha). Linha em branco e linha que
    começa com `//` ou `#` são ignoradas; sem quantidade vale 1."""
    lines: list[DeckLine] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip().lstrip("﻿")
        if not line or line.startswith(("//", "#")):
            continue
        match = _QUANTITY.match(line)
        quantity, name = (int(match["qty"]), match["name"]) if match else (1, line)
        name = _SET_SUFFIX.sub("", _SET_PREFIX.sub("", name)).strip()
        if quantity < 1 or not name:
            raise DecklistError(f"linha {number} inválida: {raw!r}")
        lines.append(DeckLine(quantity, name, number))
    return lines
