"""Scrollrack (TopDeck.gg) como segunda opinião, só em testes de integração (D17).

Não confere identidade de cor nem bracket, então não substitui o validador."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from deckbuilder.ingest.http import RateLimitedClient

VALIDATE_URL = "https://scrollrack.topdeck.gg/api/validate"


@dataclass(frozen=True)
class ScrollrackResult:
    valid: bool
    errors: list[str] = field(default_factory=list)


def to_scrollrack_list(commanders: Iterable[str], cards: Iterable[tuple[int, str]]) -> str:
    lines = ["~~Commanders~~", *(f"1 {name}" for name in commanders), "", "~~Mainboard~~"]
    lines += [f"{quantity} {name}" for quantity, name in cards]
    return "\n".join(lines)


def validate_commander(
    client: RateLimitedClient, commanders: Iterable[str], cards: Iterable[tuple[int, str]]
) -> ScrollrackResult:
    body = {"game": "mtg", "format": "commander", "list": to_scrollrack_list(commanders, cards)}
    response = client.request("POST", VALIDATE_URL, json=body)
    data: dict[str, Any] = response.json()
    return ScrollrackResult(valid=bool(data.get("valid")), errors=list(data.get("errors") or []))
