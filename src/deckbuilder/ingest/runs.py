from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.models import IngestionRun, RunStatus
from deckbuilder.ingest.http import FetchError, RateLimitedClient
from deckbuilder.ingest.results import DatasetResult, Outcome

SNAPSHOTS_TO_KEEP = 3


def last_success(session: Session, source: str, dataset: str) -> datetime | None:
    return session.scalar(
        select(func.max(IngestionRun.updated_at)).where(
            IngestionRun.source == source,
            IngestionRun.dataset == dataset,
            IngestionRun.status == RunStatus.SUCCESS,
        )
    )


def start_run(
    session_factory: sessionmaker[Session],
    source: str,
    dataset: str,
    updated_at: datetime | None,
) -> int:
    with session_factory() as session:
        run = IngestionRun(
            source=source, dataset=dataset, updated_at=updated_at, status=RunStatus.RUNNING
        )
        session.add(run)
        session.commit()
        return run.id


def finish_run(
    session_factory: sessionmaker[Session],
    run_id: int,
    *,
    updated_at: datetime | None = None,
    sha256: str | None = None,
    path: Path | None = None,
    size_bytes: int | None = None,
) -> None:
    with session_factory() as session:
        run = session.get_one(IngestionRun, run_id)
        run.status = RunStatus.SUCCESS
        run.finished_at = datetime.now(UTC)
        if updated_at is not None:
            run.updated_at = updated_at
        run.sha256 = sha256
        run.path = str(path) if path else None
        run.size_bytes = size_bytes
        session.commit()


def fail_run(session_factory: sessionmaker[Session], run_id: int, error: str) -> None:
    with session_factory() as session:
        run = session.get_one(IngestionRun, run_id)
        run.status = RunStatus.FAILED
        run.finished_at = datetime.now(UTC)
        run.error = error
        session.commit()


def snapshot_stamp(updated_at: datetime) -> str:
    return updated_at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def download_if_newer(
    client: RateLimitedClient,
    session_factory: sessionmaker[Session],
    *,
    source: str,
    dataset: str,
    updated_at: datetime,
    url: str,
    dest: Path,
) -> DatasetResult:
    """R2 e R3: baixa só se `updated_at` for mais novo que o último sucesso, e grava o snapshot."""
    with session_factory() as session:
        previous = last_success(session, source, dataset)
    if previous is not None and updated_at <= previous:
        prune_snapshots(session_factory, source, dataset)
        return DatasetResult(source, dataset, Outcome.UNCHANGED, updated_at=previous)

    run_id = start_run(session_factory, source, dataset, updated_at)
    try:
        sha256, size = client.download(url, dest)
    except (FetchError, OSError) as exc:
        fail_run(session_factory, run_id, str(exc))
        return DatasetResult(
            source, dataset, Outcome.FAILED, updated_at=updated_at, detail=str(exc)
        )
    finish_run(session_factory, run_id, sha256=sha256, path=dest, size_bytes=size)
    prune_snapshots(session_factory, source, dataset)
    return DatasetResult(
        source, dataset, Outcome.DOWNLOADED, updated_at=updated_at, size_bytes=size
    )


def prune_snapshots(
    session_factory: sessionmaker[Session],
    source: str,
    dataset: str,
    keep: int = SNAPSHOTS_TO_KEEP,
) -> int:
    """R3: mantém só os `keep` snapshots mais recentes no disco. O histórico em
    `ingestion_run` fica, com `path` nulo nos apagados."""
    with session_factory.begin() as session:
        runs = session.scalars(
            select(IngestionRun)
            .where(
                IngestionRun.source == source,
                IngestionRun.dataset == dataset,
                IngestionRun.status == RunStatus.SUCCESS,
                IngestionRun.path.is_not(None),
            )
            .order_by(IngestionRun.updated_at.desc(), IngestionRun.id.desc())
            .offset(keep)
        ).all()
        for run in runs:
            Path(run.path or "").unlink(missing_ok=True)
            run.path = None
    return len(runs)
