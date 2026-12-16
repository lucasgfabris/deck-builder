"""R27 a R30: grupos do deck, ordem dentro de cada um e nome exportado."""

from collections.abc import Sequence
from dataclasses import dataclass

GROUPS = (
    "Comandante",
    "Criaturas",
    "Mágicas",
    "Artefatos",
    "Encantamentos",
    "Planeswalkers",
    "Batalhas",
    "Terrenos",
)
# R28: o primeiro tipo da face da frente que se aplica decide o grupo.
_BY_TYPE = (
    ("Creature", "Criaturas"),
    ("Land", "Terrenos"),
    ("Instant", "Mágicas"),
    ("Sorcery", "Mágicas"),
    ("Planeswalker", "Planeswalkers"),
    ("Battle", "Batalhas"),
    ("Artifact", "Artefatos"),
    ("Enchantment", "Encantamentos"),
)


@dataclass(frozen=True)
class DeckEntry:
    name: str  # nome na base (split com " // ")
    front_name: str
    layout: str
    types: frozenset[str]
    cmc: float
    quantity: int = 1
    is_basic: bool = False
    is_commander: bool = False

    @property
    def export_name(self) -> str:
        """R30: split com o nome completo; as outras com várias faces só com a da frente."""
        return self.name if self.layout == "split" else self.front_name


def group_of(entry: DeckEntry) -> str:
    if entry.is_commander:
        return "Comandante"
    for card_type, group in _BY_TYPE:
        if card_type in entry.types:
            return group
    return "Mágicas"


def grouped(entries: Sequence[DeckEntry]) -> dict[str, list[DeckEntry]]:
    """Grupos não vazios na ordem de R27; dentro, por MV e nome, e básicos no fim (R29)."""
    groups: dict[str, list[DeckEntry]] = {group: [] for group in GROUPS}
    for entry in entries:
        groups[group_of(entry)].append(entry)
    for items in groups.values():
        items.sort(key=lambda e: (e.is_basic, e.cmc, e.export_name))
    return {group: items for group, items in groups.items() if items}
