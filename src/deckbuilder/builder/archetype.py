"""R22 e R23: cotas e pesos de pontuação por arquétipo, em `config/archetypes/*.yaml`."""

from collections.abc import Sequence
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

DEFAULT = "default"
DEFAULT_LANDS = 37


class Weights(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    theme: float
    commander: float
    synergy: float
    role: float
    popularity: float
    curve: float
    off_theme: float


class Archetype(BaseModel):
    """`themes` são os temas que o arquétipo traz junto, com peso."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = DEFAULT
    themes: dict[str, float] = Field(default_factory=dict)
    quotas: dict[str, int] = Field(default_factory=dict)
    targets: dict[str, int] = Field(default_factory=dict)  # cartas por tema pedido (tribal...)
    weights: Weights | None = None
    lands: int = DEFAULT_LANDS


def load_archetypes(directory: Path) -> dict[str, Archetype]:
    found: dict[str, Archetype] = {}
    for path in sorted(directory.glob("*.yaml")):
        with path.open(encoding="utf-8") as fh:
            found[path.stem] = Archetype.model_validate({**yaml.safe_load(fh), "name": path.stem})
    if DEFAULT not in found or found[DEFAULT].weights is None:
        raise ValueError(f"falta {directory / 'default.yaml'} com quotas e weights")
    return found


def choose_archetype(archetypes: dict[str, Archetype], themes: Sequence[str]) -> Archetype:
    """O arquétipo do primeiro tema pedido que tiver um, completado com o padrão."""
    base = archetypes[DEFAULT]
    for theme in themes:
        key = "tribal" if theme.startswith("tribal:") else theme
        if theme.startswith("keyword:"):
            continue
        if found := archetypes.get(key):
            return found.model_copy(
                update={
                    "quotas": {**base.quotas, **found.quotas},
                    "targets": {**base.targets, **found.targets},
                    "weights": found.weights or base.weights,
                }
            )
    return base
