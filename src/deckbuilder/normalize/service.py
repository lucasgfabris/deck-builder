from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.models import IngestionRun, RunStatus, ScryfallMigration
from deckbuilder.ingest.bulk import BULK_TYPES
from deckbuilder.ingest.bulk import SOURCE as SCRYFALL
from deckbuilder.normalize.loader import LoadSummary, load_all


class LoadError(Exception):
    pass


def latest_snapshots(session: Session) -> dict[str, IngestionRun]:
    runs = session.scalars(
        select(IngestionRun)
        .where(
            IngestionRun.source == SCRYFALL,
            IngestionRun.dataset.in_(BULK_TYPES),
            IngestionRun.status == RunStatus.SUCCESS,
        )
        .order_by(IngestionRun.updated_at.desc(), IngestionRun.id.desc())
    )
    latest: dict[str, IngestionRun] = {}
    for run in runs:
        latest.setdefault(run.dataset, run)
    return latest


def dataset_of(snapshot: Path) -> str:
    """`data/raw/scryfall/<dataset>/<stamp>.jsonl.gz` → `<dataset>`."""
    if snapshot.parent.parent.name != SCRYFALL or snapshot.parent.name not in BULK_TYPES:
        raise LoadError(f"{snapshot} não é um snapshot do Scryfall em data/raw/scryfall/<dataset>/")
    return snapshot.parent.name


def run_load(
    session_factory: sessionmaker[Session],
    overrides: dict[str, Path] | None = None,
    force: bool = False,
) -> LoadSummary | None:
    """Carrega os snapshots mais recentes se houver algum novo; `force` recarrega sempre."""
    overrides = overrides or {}
    with session_factory() as session:
        runs = latest_snapshots(session)
        pending_migrations = session.scalar(
            select(ScryfallMigration.id).where(ScryfallMigration.applied_at.is_(None)).limit(1)
        )
    available = set(runs) | set(overrides)
    missing = [dataset for dataset in BULK_TYPES if dataset not in available]
    if missing:
        raise LoadError(f"sem snapshot de {', '.join(missing)}: rode `deckbuilder ingest` antes")

    has_new = any(run.loaded_at is None for run in runs.values()) or pending_migrations
    if not (force or overrides or has_new):
        return None

    snapshots = {dataset: Path(run.path or "") for dataset, run in runs.items()} | overrides
    for dataset, path in snapshots.items():
        if not path.is_file():
            raise LoadError(f"snapshot de {dataset} não encontrado: {path}")

    summary = load_all(session_factory, snapshots)

    used = [run.id for dataset, run in runs.items() if snapshots[dataset] == Path(run.path or "")]
    with session_factory.begin() as session:
        session.execute(
            update(IngestionRun)
            .where(IngestionRun.id.in_(used))
            .values(loaded_at=datetime.now(UTC))
        )
    return summary
