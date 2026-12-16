"""Nome oficial em português de cada tribo do pool, tirado das cartas impressas em português.

Uso: uv run python scripts/tribe_names_pt.py > nomes.json

Para cada tipo de criatura com pelo menos `min_cards` cartas, busca no Scryfall cartas em
português daquele tipo e compara a linha de tipo em inglês com a impressa ("Creature — Bear" e
"Criatura — Urso"). Vence o nome mais comum. O resultado é revisado à mão antes de entrar em
`config/ontology/themes.yaml` (aliases das tribos), porque o plural sai de regra.
"""

import json
import sys
import time
from collections import Counter
from typing import Any

import httpx

from deckbuilder.config import get_settings
from deckbuilder.db.session import get_sessionmaker
from deckbuilder.enrich.ontology import load_ontology
from deckbuilder.enrich.service import load_tribes
from deckbuilder.ingest.http import USER_AGENT

SEARCH = "https://api.scryfall.com/cards/search"
DASH = " — "


def subtypes(line: str) -> list[str]:
    return line.split(DASH, 1)[1].split() if DASH in line else []


def faces(card: dict[str, Any]) -> list[dict[str, Any]]:
    return card.get("card_faces") or [card]


def portuguese_name(http: httpx.Client, tribe: str) -> tuple[str | None, int]:
    response = http.get(SEARCH, params={"q": f't:"{tribe}" lang:pt', "unique": "prints"})
    time.sleep(0.15)  # o Scryfall pede de 50 a 100 ms entre pedidos
    if response.status_code == 404:
        return None, 0
    response.raise_for_status()
    votes: Counter[str] = Counter()
    for card in response.json()["data"]:
        for face in faces(card):
            english = subtypes(face.get("type_line", ""))
            printed = face.get("printed_type_line", "")
            if tribe not in english or DASH not in printed:
                continue
            words = printed.split(DASH, 1)[1].split()
            if english == [tribe]:
                votes[" ".join(words)] += 3  # um subtipo só: a tradução inteira é dele
            elif len(words) == len(english):
                votes[words[english.index(tribe)]] += 1
    if not votes:
        return None, 0
    name, count = votes.most_common(1)[0]
    return name, count


def main() -> None:
    ontology = load_ontology(get_settings().ontology_dir)
    with get_sessionmaker()() as session:
        tribes = sorted(set(load_tribes(session, ontology).names.values()))
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    found: dict[str, str | None] = {}
    with httpx.Client(headers=headers, timeout=30) as http:
        for tribe in tribes:
            name, votes = portuguese_name(http, tribe)
            found[tribe] = name
            print(f"{tribe}: {name} ({votes})", file=sys.stderr)
    json.dump(found, sys.stdout, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
