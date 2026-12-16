"""D11: ontologia de funções e temas em `config/ontology/*.yaml`.

Um padrão casa quando todos os seus campos casam (texto, keyword, tipo, subtipo, tag).
As Oracle Tags são citadas pelo slug, mas valem pelo `id` (o slug pode mudar): o mapa
`oracle_tags` do arquivo liga um ao outro."""

import re
import uuid
from enum import IntEnum
from functools import cached_property
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

TRIBAL = "tribal:"
ANY_TRIBE = "tribal:*"  # "tribal" sem tribo: vale a do comandante
KEYWORD = "keyword:"
TAG = "tag:"  # tema montado na hora a partir de uma Oracle Tag (intent.match_tags)


class OntologyError(ValueError):
    pass


class Strength(IntEnum):
    WEAK = 1
    MEDIAN = 2
    STRONG = 3
    VERY_STRONG = 4

    @classmethod
    def of(cls, weight: str) -> "Strength":
        return cls[weight.upper()]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Pattern(_Model):
    text: str | None = None
    not_text: str | None = None
    keyword: str | None = None
    type: str | None = None
    not_type: str | None = None
    subtype: str | None = None
    supertype: str | None = None  # Snow, Legendary...
    max_power: int | None = None  # criatura com poder numérico até este valor
    min_power: int | None = None  # criatura com poder numérico a partir deste valor
    tag: str | None = None
    exclude_tags: tuple[str, ...] = ()
    strength: Literal["weak", "median", "strong", "very_strong"] = "median"

    @model_validator(mode="after")
    def _has_condition(self) -> "Pattern":
        conditions = (self.text, self.keyword, self.type, self.subtype, self.supertype, self.tag)
        if not any(conditions) and self.max_power is None and self.min_power is None:
            raise ValueError(
                "padrão sem condição (text, keyword, type, subtype, supertype, poder ou tag)"
            )
        return self

    @cached_property
    def text_re(self) -> re.Pattern[str] | None:
        return re.compile(self.text, re.IGNORECASE) if self.text else None

    @cached_property
    def not_text_re(self) -> re.Pattern[str] | None:
        return re.compile(self.not_text, re.IGNORECASE) if self.not_text else None


class Role(_Model):
    label: str
    description: str
    patterns: tuple[Pattern, ...]
    aliases: tuple[str, ...] = ()


class Theme(_Model):
    label: str
    description: str
    provides: tuple[Pattern, ...] = ()
    consumes: tuple[Pattern, ...] = ()
    aliases: tuple[str, ...] = ()


class TribalRule(_Model):
    """`tribal:<Tipo>` para tipos de criatura com pelo menos `min_cards` criaturas legais."""

    min_cards: int = 30
    plurals: dict[str, str] = Field(default_factory=dict)
    aliases: dict[str, tuple[str, ...]] = Field(default_factory=dict)


class RolesFile(_Model):
    oracle_tags: dict[str, uuid.UUID] = Field(default_factory=dict)
    roles: dict[str, Role]


class ThemesFile(_Model):
    oracle_tags: dict[str, uuid.UUID] = Field(default_factory=dict)
    tribal: TribalRule = TribalRule()
    keywords: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    themes: dict[str, Theme]


class Ontology(_Model):
    roles: dict[str, Role]
    themes: dict[str, Theme]
    tribal: TribalRule
    oracle_tags: dict[str, uuid.UUID]
    keywords: dict[str, tuple[str, ...]] = Field(default_factory=dict)

    def tag_id(self, slug: str) -> uuid.UUID:
        return self.oracle_tags[slug]

    def theme_label(self, theme: str) -> str:
        """Nome do tema para mostrar: `tribal de Elf`, `trample (atropelar)`, `Tokens`."""
        if theme == ANY_TRIBE:
            return "tribal (tribo do comandante)"
        if theme.startswith(TRIBAL):
            return f"tribal de {theme.removeprefix(TRIBAL)}"
        if theme.startswith(TAG):
            return f"{theme.removeprefix(TAG)} (tag do Scryfall)"
        if theme.endswith("#fontes"):
            base = self.theme_label(theme.removesuffix("#fontes"))
            return f"{base}: fontes que dão a outras criaturas"
        if theme.startswith(KEYWORD):
            name = theme.removeprefix(KEYWORD)
            aliases = self.keywords.get(name, ())
            return f"{name.lower()} ({aliases[0]})" if aliases else name.lower()
        found = self.themes.get(theme)
        return found.label.lower() if found else theme

    @property
    def vocabulary(self) -> list[str]:
        return sorted(self.themes)


def _check_tags(patterns: list[Pattern], known: dict[str, uuid.UUID], where: str) -> None:
    for pattern in patterns:
        for slug in (pattern.tag, *pattern.exclude_tags):
            if slug and slug not in known:
                raise OntologyError(f"{where}: tag {slug!r} sem id em oracle_tags")


def load_ontology(directory: Path) -> Ontology:
    with (directory / "roles.yaml").open(encoding="utf-8") as fh:
        roles = RolesFile.model_validate(yaml.safe_load(fh))
    with (directory / "themes.yaml").open(encoding="utf-8") as fh:
        themes = ThemesFile.model_validate(yaml.safe_load(fh))
    tags = {**roles.oracle_tags, **themes.oracle_tags}
    for name, role in roles.roles.items():
        _check_tags(list(role.patterns), tags, f"função {name}")
    for name, theme in themes.themes.items():
        _check_tags([*theme.provides, *theme.consumes], tags, f"tema {name}")
        for pattern in (*theme.provides, *theme.consumes):
            _ = pattern.text_re, pattern.not_text_re  # regex inválida falha aqui
    for role in roles.roles.values():
        for pattern in role.patterns:
            _ = pattern.text_re, pattern.not_text_re
    return Ontology(
        roles=roles.roles,
        themes=themes.themes,
        tribal=themes.tribal,
        oracle_tags=tags,
        keywords=themes.keywords,
    )
