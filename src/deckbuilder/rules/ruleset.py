from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class RulesetError(Exception):
    pass


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class BracketLimits(_Frozen):
    """Limites de um bracket. `None` é sem limite."""

    name: str
    game_changers: int | None
    fast_mana_game_changers: int | None
    extra_turn_cards: int | None
    two_card_combos: bool
    mass_land_denial: bool


class TagRule(_Frozen):
    """Carta marcada com `tag`, menos as de `ignore_types` (face da frente) e as de `ignore`."""

    tag: str
    ignore_types: frozenset[str] = frozenset()
    ignore: frozenset[str] = frozenset()


class Ruleset(_Frozen):
    """D16: correções de banlist e limites de bracket, versionados em `config/rulesets/`."""

    version: str
    effective: date
    banlist_overrides: dict[str, Literal["banned", "legal"]] = Field(default_factory=dict)
    refused_companions: frozenset[str] = frozenset()
    default_bracket: int = 3
    fast_mana_category: str
    extra_turns: TagRule
    mass_land_denial: TagRule
    brackets: dict[int, BracketLimits]

    def limits(self, bracket: int) -> BracketLimits:
        try:
            return self.brackets[bracket]
        except KeyError:
            valid = ", ".join(str(number) for number in sorted(self.brackets))
            raise RulesetError(f"bracket {bracket} não existe (use {valid})") from None


def load_ruleset(path: Path) -> Ruleset:
    with path.open(encoding="utf-8") as fh:
        return Ruleset.model_validate(yaml.safe_load(fh))


def active_ruleset(directory: Path) -> Ruleset:
    """O ruleset ativo é o arquivo mais recente (`AAAA-MM.yaml`) da pasta."""
    files = sorted(directory.glob("*.yaml"))
    if not files:
        raise RulesetError(f"nenhum ruleset em {directory}")
    return load_ruleset(files[-1])
