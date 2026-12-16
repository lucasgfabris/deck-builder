from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.models import IngestionRun, RunStatus
from deckbuilder.normalize.service import LoadError, dataset_of, run_load
from tests.normalize.factories import scryfall_card
from tests.normalize.test_loader import snapshot_set

pytestmark = pytest.mark.db


def register_runs(session_factory: sessionmaker[Session], snapshots: dict[str, Path]) -> None:
    with session_factory.begin() as session:
        for dataset, path in snapshots.items():
            session.add(
                IngestionRun(
                    source="scryfall",
                    dataset=dataset,
                    updated_at=datetime(2026, 12, 15, tzinfo=UTC),
                    path=str(path),
                    status=RunStatus.SUCCESS,
                )
            )


def test_loads_new_snapshots_once(session_factory: sessionmaker[Session], tmp_path: Path) -> None:
    register_runs(session_factory, snapshot_set(tmp_path, [scryfall_card("A")]))

    first = run_load(session_factory)
    second = run_load(session_factory)

    assert first is not None
    assert first.cards == 1
    assert second is None
    with session_factory() as session:
        assert all(run.loaded_at for run in session.scalars(select(IngestionRun)))


def test_force_reloads_even_without_new_snapshot(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    register_runs(session_factory, snapshot_set(tmp_path, [scryfall_card("A")]))
    run_load(session_factory)
    assert run_load(session_factory, force=True) is not None


def test_missing_snapshot_is_an_error(session_factory: sessionmaker[Session]) -> None:
    with pytest.raises(LoadError, match="oracle_cards"):
        run_load(session_factory)


@pytest.mark.parametrize(
    ("path", "dataset"),
    [
        (Path("data/raw/scryfall/oracle_cards/20261215T220157Z.jsonl.gz"), "oracle_cards"),
        (Path("data/raw/scryfall/default_cards/x.jsonl.gz"), "default_cards"),
    ],
)
def test_dataset_of(path: Path, dataset: str) -> None:
    assert dataset_of(path) == dataset


def test_dataset_of_rejects_other_files() -> None:
    with pytest.raises(LoadError):
        dataset_of(Path("data/raw/spellbook/variants/x.json.gz"))
