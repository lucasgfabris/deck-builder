from dataclasses import dataclass

SUPERTYPES = frozenset({"Basic", "Elite", "Legendary", "Ongoing", "Snow", "Token", "World"})
MULTIWORD_SUBTYPES = ("Time Lord",)
TYPE_SEPARATOR = "—"


@dataclass(frozen=True)
class TypeLine:
    supertypes: tuple[str, ...]
    types: tuple[str, ...]
    subtypes: tuple[str, ...]


def parse_type_line(line: str) -> TypeLine:
    left, _, right = line.partition(TYPE_SEPARATOR)
    words = left.split()
    return TypeLine(
        supertypes=tuple(word for word in words if word in SUPERTYPES),
        types=tuple(word for word in words if word not in SUPERTYPES),
        subtypes=_split_subtypes(right),
    )


def _split_subtypes(text: str) -> tuple[str, ...]:
    subtypes: list[str] = []
    remaining = text.strip()
    while remaining:
        multiword = next((m for m in MULTIWORD_SUBTYPES if remaining.startswith(m)), None)
        if multiword and remaining[len(multiword) : len(multiword) + 1] in ("", " "):
            subtypes.append(multiword)
            remaining = remaining[len(multiword) :].strip()
            continue
        word, _, remaining = remaining.partition(" ")
        subtypes.append(word)
        remaining = remaining.strip()
    return tuple(subtypes)
