import uuid
from dataclasses import dataclass, field
from enum import StrEnum


class ViolationCode(StrEnum):
    """R18."""

    DECK_SIZE = "DECK_SIZE"
    COLOR_IDENTITY = "COLOR_IDENTITY"
    SINGLETON = "SINGLETON"
    BANNED = "BANNED"
    COMMANDER_INVALID = "COMMANDER_INVALID"
    PARTNER_INVALID = "PARTNER_INVALID"
    COMPANION_INVALID = "COMPANION_INVALID"
    BRACKET = "BRACKET"
    NOT_PAPER = "NOT_PAPER"
    UNKNOWN_CARD = "UNKNOWN_CARD"


@dataclass(frozen=True)
class Violation:
    code: ViolationCode
    message: str
    card: str | None = None

    def __str__(self) -> str:
        where = f" {self.card}" if self.card else ""
        return f"{self.code}{where}: {self.message}"


@dataclass
class Deck:
    """Deck já resolvido. `cards` não inclui comandantes nem companion; `unknown` são os
    nomes da lista que não existem na base, com a quantidade (contam no tamanho)."""

    commanders: list[uuid.UUID]
    cards: dict[uuid.UUID, int]
    companion: uuid.UUID | None = None
    unknown: dict[str, int] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return len(self.commanders) + sum(self.cards.values()) + sum(self.unknown.values())
