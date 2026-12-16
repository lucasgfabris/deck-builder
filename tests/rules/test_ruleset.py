from pathlib import Path

import pytest

from deckbuilder.rules.ruleset import RulesetError, active_ruleset, load_ruleset

RULESETS = Path(__file__).resolve().parents[2] / "config" / "rulesets"


def test_active_ruleset_is_the_latest_file(tmp_path: Path) -> None:
    current = (RULESETS / "2026-12.yaml").read_text(encoding="utf-8")
    (tmp_path / "2026-01.yaml").write_text(
        current.replace('version: "2026-12"', 'version: "2026-01"'), encoding="utf-8"
    )
    (tmp_path / "2026-12.yaml").write_text(current, encoding="utf-8")
    assert active_ruleset(tmp_path).version == "2026-12"


def test_shipped_ruleset_matches_december_2026_brackets() -> None:
    ruleset = load_ruleset(RULESETS / "2026-12.yaml")
    clash = ruleset.limits(3)
    assert (clash.name, clash.game_changers, clash.fast_mana_game_changers) == ("Clash", 3, 0)
    high_power = ruleset.limits(4)
    assert (high_power.game_changers, high_power.fast_mana_game_changers) == (6, 3)
    assert ruleset.limits(5).game_changers is None
    assert "Lutri, the Spellchaser" in ruleset.refused_companions


def test_unknown_bracket_and_empty_folder_are_errors(tmp_path: Path) -> None:
    with pytest.raises(RulesetError, match="bracket 6"):
        load_ruleset(RULESETS / "2026-12.yaml").limits(6)
    with pytest.raises(RulesetError, match="nenhum ruleset"):
        active_ruleset(tmp_path)
