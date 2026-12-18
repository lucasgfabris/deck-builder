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
    color_count: int | None = None  # "quatro cores" sem dizer quais
    excluded_colors: int = 0  # máscara das cores que não podem entrar ("sem azul")
    themes: list[ThemeWeight] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)  # funções pedidas, que ganham mais vagas
    bracket: int = 3
    include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    # Tipo de carta → quantas no máximo, fora o comandante: "sem criaturas" é {"Creature": 0}.
    type_limits: dict[str, int] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
    ignored: list[str] = Field(default_factory=list)  # palavras da ideia que não casaram com nada

    def understood(self) -> bool:
        """Há algo para montar: tema, função, comandante, cores, carta pedida ou limite de tipo."""
        return bool(
            self.themes
            or self.roles
            or self.commanders
            or self.colors is not None
            or self.color_count is not None
            or self.excluded_colors
            or self.include
            or self.type_limits
        )

    def excluded_types(self) -> frozenset[str]:
        return frozenset(kind for kind, limit in self.type_limits.items() if limit == 0)
