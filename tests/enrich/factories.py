import uuid
from pathlib import Path
from typing import Any

from deckbuilder.enrich.extractor import CardView, TagIndex, Tribes
from deckbuilder.enrich.ontology import Ontology, Strength, load_ontology

ROOT = Path(__file__).resolve().parents[2]
ONTOLOGY = load_ontology(ROOT / "config" / "ontology")


def view(text: str, *types: str, **fields: Any) -> CardView:
    for key in ("subtypes", "keywords"):
        if key in fields:
            fields[key] = frozenset(fields[key])
    return CardView(
        oracle_id=fields.pop("oracle_id", uuid.uuid4()),
        name=fields.pop("name", "Test Card"),
        text=text,
        types=frozenset(types or ("Creature",)),
        **fields,
    )


def tag_index(
    ontology: Ontology = ONTOLOGY,
    extra: dict[str, uuid.UUID] | None = None,
    edges: list[tuple[str, str]] | None = None,
) -> TagIndex:
    slugs = {**ontology.oracle_tags, **(extra or {})}
    ids = {slug: tag_id for slug, tag_id in slugs.items()}
    return TagIndex.build(
        [(ids[parent], ids[child]) for parent, child in edges or []],
        {tag_id: slug for slug, tag_id in ids.items()},
    )


def tagged(*slugs: str, extra: dict[str, uuid.UUID] | None = None) -> dict[uuid.UUID, Strength]:
    known = {**ONTOLOGY.oracle_tags, **(extra or {})}
    return {known[slug]: Strength.MEDIAN for slug in slugs}


TRIBES = Tribes.build(["Elf", "Zombie", "Goblin"], ONTOLOGY.tribal.plurals)
