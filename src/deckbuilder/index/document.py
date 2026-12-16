"""D7: documento canônico (o texto de jogo) e funcional (o que a carta faz, em português)."""

from collections.abc import Iterable

from deckbuilder.enrich.extractor import CONSUMES, PROVIDES, ROLE, CardView
from deckbuilder.enrich.ontology import Ontology

CANONICAL = "canonical"
FUNCTIONAL = "functional"


def canonical_document(view: CardView, type_line: str, mana_cost: str, cmc: float) -> str:
    head = " | ".join(part for part in (type_line, mana_cost, f"MV {cmc:g}") if part)
    lines = [head, view.text]
    if view.keywords:
        lines.append(f"Keywords: {', '.join(sorted(view.keywords))}")
    return "\n".join(line for line in lines if line)


def _describe(feature: str, ontology: Ontology) -> str:
    if feature.startswith("tribal:"):
        tribe = feature.removeprefix("tribal:")
        names = ", ".join((tribe, *ontology.tribal.aliases.get(tribe, ())))
        return f"Tribal de {names}."
    theme = ontology.themes.get(feature)
    return f"{theme.label}: {theme.description}" if theme else ""


def functional_document(features: Iterable[tuple[str, str]], ontology: Ontology) -> str | None:
    """`features` são pares (nome, relação). `None` quando a carta não tem função nem tema."""
    ordered = sorted(features)
    lines = []
    for name, relation in ordered:
        if relation == ROLE and name in ontology.roles:
            role = ontology.roles[name]
            lines.append(f"Função {role.label}: {role.description}")
    for relation, prefix in ((PROVIDES, "Habilita"), (CONSUMES, "Se beneficia de")):
        for name, found in ordered:
            if found == relation and (text := _describe(name, ontology)):
                lines.append(f"{prefix} {text}")
    return "\n".join(lines) or None
