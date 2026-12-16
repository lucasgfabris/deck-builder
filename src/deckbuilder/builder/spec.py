"""R20: o que o deck deve ser."""

from pydantic import BaseModel, ConfigDict, Field


class ThemeWeight(BaseModel):
    model_config = ConfigDict(frozen=True)

    theme: str
    weight: float = 1.0


class DeckSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idea: str = ""
    commanders: list[str] = Field(default_factory=list, max_length=2)
    colors: int | None = None  # máscara WUBRG; 0 é incolor
    themes: list[ThemeWeight] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)  # funções pedidas, que ganham mais vagas
    bracket: int = 3
    include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
