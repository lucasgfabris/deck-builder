from pathlib import Path

import pytest
from pydantic import ValidationError

from deckbuilder.enrich.ontology import OntologyError, Pattern, load_ontology
from tests.enrich.factories import ONTOLOGY, ROOT

PLAN_ROLES = {
    "ramp",
    "draw",
    "removal",
    "board_wipe",
    "counterspell",
    "tutor",
    "protection",
    "recursion",
    "win_condition",
}


def test_shipped_ontology_has_plan_roles_and_the_common_strategies() -> None:
    assert set(ONTOLOGY.roles) == PLAN_ROLES
    assert 60 <= len(ONTOLOGY.themes) <= 90
    assert ONTOLOGY.vocabulary == sorted(ONTOLOGY.themes)


def test_tag_without_id_is_an_error(tmp_path: Path) -> None:
    roles = (ROOT / "config" / "ontology" / "roles.yaml").read_text(encoding="utf-8")
    (tmp_path / "roles.yaml").write_text(
        roles.replace("  ramp: 2f3e4ad7", "  rampx: 2f3e4ad7"), encoding="utf-8"
    )
    (tmp_path / "themes.yaml").write_text(
        (ROOT / "config" / "ontology" / "themes.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    with pytest.raises(OntologyError, match="'ramp'"):
        load_ontology(tmp_path)


def test_pattern_needs_a_condition() -> None:
    with pytest.raises(ValidationError, match="sem condição"):
        Pattern(not_text="x")
