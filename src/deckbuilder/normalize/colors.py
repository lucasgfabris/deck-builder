from collections.abc import Iterable

COLOR_BITS = {"W": 1, "U": 2, "B": 4, "R": 8, "G": 16, "C": 32}
WUBRG = ("W", "U", "B", "R", "G")


def to_mask(colors: Iterable[str] | None) -> int:
    mask = 0
    for color in colors or ():
        mask |= COLOR_BITS.get(color, 0)
    return mask


def from_mask(mask: int) -> list[str]:
    return [color for color in (*WUBRG, "C") if mask & COLOR_BITS[color]]


def fits_identity(card_mask: int, commander_mask: int) -> bool:
    return card_mask & ~commander_mask & 0b11111 == 0
