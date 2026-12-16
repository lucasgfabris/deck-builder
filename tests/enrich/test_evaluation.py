from pathlib import Path

from deckbuilder.enrich.evaluation import Score, load_labels, score


def test_load_labels_accepts_cards_without_roles(tmp_path: Path) -> None:
    path = tmp_path / "labels.yaml"
    path.write_text("labels:\n  Sol Ring: [ramp]\n  Grizzly Bears: []\n  Island:\n", "utf-8")
    assert load_labels(path) == {
        "Sol Ring": frozenset({"ramp"}),
        "Grizzly Bears": frozenset(),
        "Island": frozenset(),
    }


def test_score_counts_hits_misses_and_extras() -> None:
    labels = {
        "A": frozenset({"ramp"}),
        "B": frozenset({"ramp"}),
        "C": frozenset(),
        "D": frozenset({"draw"}),
    }
    predicted = {"A": frozenset({"ramp"}), "C": frozenset({"ramp"}), "D": frozenset({"draw"})}

    result = score(labels, predicted, "ramp")
    assert result == Score(true_positives=1, false_positives=1, false_negatives=1)
    assert result.precision == result.recall == 0.5
    assert score(labels, predicted, "tutor").precision is None
