import gzip
import uuid
from pathlib import Path
from typing import Any

import orjson


def scryfall_card(name: str, **overrides: Any) -> dict[str, Any]:
    """Objeto de carta do Scryfall com o mínimo de campos, no formato do bulk."""
    card: dict[str, Any] = {
        "object": "card",
        "id": str(uuid.uuid4()),
        "oracle_id": str(uuid.uuid4()),
        "name": name,
        "layout": "normal",
        "type_line": "Creature — Elf",
        "mana_cost": "{1}{G}",
        "cmc": 2.0,
        "oracle_text": "",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "legalities": {"commander": "legal"},
        "set": "tst",
        "collector_number": "1",
        "lang": "en",
        "released_at": "2026-01-01",
        "games": ["paper"],
        "digital": False,
        "prices": {"usd": "0.10"},
    }
    card.update(overrides)
    return card


def face(name: str, type_line: str, oracle_text: str = "", **extra: Any) -> dict[str, Any]:
    return {
        "object": "card_face",
        "name": name,
        "type_line": type_line,
        "oracle_text": oracle_text,
        "mana_cost": extra.pop("mana_cost", ""),
        **extra,
    }


def write_jsonl_gz(path: Path, rows: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wb") as fh:
        for row in rows:
            fh.write(orjson.dumps(row) + b"\n")
    return path
