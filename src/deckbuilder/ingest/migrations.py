import uuid
from datetime import UTC, date, datetime, time
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.models import ScryfallMigration
from deckbuilder.ingest.http import FetchError
from deckbuilder.ingest.results import DatasetResult, Outcome
from deckbuilder.ingest.runs import fail_run, finish_run, start_run
from deckbuilder.ingest.scryfall_client import ScryfallClient

SOURCE = "scryfall"
DATASET = "migrations"


class MigrationItem(BaseModel):
    id: uuid.UUID
    performed_at: date
    migration_strategy: Literal["merge", "delete"]
    old_scryfall_id: uuid.UUID
    new_scryfall_id: uuid.UUID | None = None
    note: str | None = None


def ingest_migrations(
    scryfall: ScryfallClient, session_factory: sessionmaker[Session]
) -> DatasetResult:
    """R7: guarda as migrações novas. A aplicação em `printing` acontece na normalização."""
    with session_factory() as session:
        cursor = session.scalar(select(func.max(ScryfallMigration.performed_at)))

    run_id = start_run(session_factory, SOURCE, DATASET, None)
    inserted = 0
    newest: date | None = cursor
    try:
        for page in scryfall.iter_pages("/migrations"):
            items = [MigrationItem.model_validate(raw) for raw in page]
            if not items:
                break
            inserted += _store(session_factory, items)
            page_newest = max(item.performed_at for item in items)
            newest = page_newest if newest is None else max(newest, page_newest)
            if cursor is not None and min(item.performed_at for item in items) < cursor:
                break
    except (FetchError, ValueError) as exc:
        fail_run(session_factory, run_id, str(exc))
        return DatasetResult(SOURCE, DATASET, Outcome.FAILED, detail=str(exc))

    updated_at = datetime.combine(newest, time.min, tzinfo=UTC) if newest else None
    finish_run(session_factory, run_id, updated_at=updated_at)
    outcome = Outcome.DOWNLOADED if inserted else Outcome.UNCHANGED
    return DatasetResult(
        SOURCE, DATASET, outcome, updated_at=updated_at, detail=f"{inserted} novas"
    )


def _store(session_factory: sessionmaker[Session], items: list[MigrationItem]) -> int:
    rows = [
        {
            "id": item.id,
            "performed_at": item.performed_at,
            "strategy": item.migration_strategy,
            "old_scryfall_id": item.old_scryfall_id,
            "new_scryfall_id": item.new_scryfall_id,
            "note": item.note,
        }
        for item in items
    ]
    statement = (
        insert(ScryfallMigration)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["id"])
        .returning(ScryfallMigration.id)
    )
    with session_factory() as session:
        inserted = len(session.execute(statement).all())
        session.commit()
    return inserted
