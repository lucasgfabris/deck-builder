from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import respx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.models import IngestionRun, RunStatus
from deckbuilder.ingest.bulk import ingest_bulk
from deckbuilder.ingest.results import Outcome
from deckbuilder.ingest.scryfall_client import ScryfallClient
from tests.ingest.fakes import make_client

pytestmark = pytest.mark.db

BULK_URL = "https://api.scryfall.com/bulk-data"
FILE_URL = "https://data.scryfall.io/oracle-cards/oracle-cards-20261215220157.jsonl.gz"


def bulk_payload(updated_at: str) -> dict[str, Any]:
    return {
        "object": "list",
        "data": [
            {
                "object": "bulk_data",
                "type": "oracle_cards",
                "updated_at": updated_at,
                "jsonl_download_uri": FILE_URL,
                "compressed_size": 10,
            }
        ],
    }


def runs(session_factory: sessionmaker[Session]) -> list[IngestionRun]:
    with session_factory() as session:
        return list(session.scalars(select(IngestionRun).order_by(IngestionRun.id)))


@respx.mock
def test_first_run_downloads_and_records_snapshot(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    respx.get(BULK_URL).respond(json=bulk_payload("2026-12-15T22:01:57.660+00:00"))
    respx.get(FILE_URL).respond(content=b"conteudo")

    with make_client() as client:
        [result] = ingest_bulk(ScryfallClient(client), session_factory, tmp_path, ("oracle_cards",))

    assert result.outcome is Outcome.DOWNLOADED
    dest = tmp_path / "scryfall" / "oracle_cards" / "20261215T220157Z.jsonl.gz"
    assert dest.read_bytes() == b"conteudo"
    [run] = runs(session_factory)
    assert run.status == RunStatus.SUCCESS
    assert run.path == str(dest)
    assert run.size_bytes == len(b"conteudo")
    assert run.updated_at == datetime(2026, 12, 15, 22, 1, 57, 660000, tzinfo=UTC)


@respx.mock
def test_second_run_with_same_updated_at_does_not_download(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    respx.get(BULK_URL).respond(json=bulk_payload("2026-12-15T22:01:57.660+00:00"))
    file_route = respx.get(FILE_URL).respond(content=b"conteudo")

    with make_client() as client:
        scryfall = ScryfallClient(client)
        ingest_bulk(scryfall, session_factory, tmp_path, ("oracle_cards",))
        [result] = ingest_bulk(scryfall, session_factory, tmp_path, ("oracle_cards",))

    assert result.outcome is Outcome.UNCHANGED
    assert file_route.call_count == 1
    assert len(runs(session_factory)) == 1


@respx.mock
def test_newer_updated_at_downloads_again(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    respx.get(BULK_URL).mock(
        side_effect=[
            respx.MockResponse(json=bulk_payload("2026-12-15T22:01:57+00:00")),
            respx.MockResponse(json=bulk_payload("2026-12-16T22:01:57+00:00")),
        ]
    )
    respx.get(FILE_URL).respond(content=b"conteudo")

    with make_client() as client:
        scryfall = ScryfallClient(client)
        ingest_bulk(scryfall, session_factory, tmp_path, ("oracle_cards",))
        [result] = ingest_bulk(scryfall, session_factory, tmp_path, ("oracle_cards",))

    assert result.outcome is Outcome.DOWNLOADED
    assert len(list((tmp_path / "scryfall" / "oracle_cards").iterdir())) == 2


@respx.mock
def test_failed_download_marks_run_failed_and_keeps_previous_snapshot(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    respx.get(BULK_URL).mock(
        side_effect=[
            respx.MockResponse(json=bulk_payload("2026-12-15T22:01:57+00:00")),
            respx.MockResponse(json=bulk_payload("2026-12-16T22:01:57+00:00")),
        ]
    )
    respx.get(FILE_URL).mock(
        side_effect=[respx.MockResponse(content=b"v1")] + [respx.MockResponse(500)] * 4
    )

    with make_client() as client:
        scryfall = ScryfallClient(client)
        ingest_bulk(scryfall, session_factory, tmp_path, ("oracle_cards",))
        [result] = ingest_bulk(scryfall, session_factory, tmp_path, ("oracle_cards",))

    assert result.outcome is Outcome.FAILED
    assert [run.status for run in runs(session_factory)] == [RunStatus.SUCCESS, RunStatus.FAILED]
    previous = tmp_path / "scryfall" / "oracle_cards" / "20261215T220157Z.jsonl.gz"
    assert previous.read_bytes() == b"v1"


@respx.mock
def test_missing_bulk_type_is_reported(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    respx.get(BULK_URL).respond(json=bulk_payload("2026-12-15T22:01:57+00:00"))
    with make_client() as client:
        [result] = ingest_bulk(ScryfallClient(client), session_factory, tmp_path, ("rulings",))
    assert result.outcome is Outcome.FAILED
    assert result.detail == "ausente em /bulk-data"


@respx.mock
def test_keeps_only_the_three_latest_snapshots(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    days = ["12", "13", "14", "15"]
    respx.get(BULK_URL).mock(
        side_effect=[
            respx.MockResponse(json=bulk_payload(f"2026-12-{day}T22:01:57+00:00")) for day in days
        ]
    )
    respx.get(FILE_URL).respond(content=b"conteudo")

    with make_client() as client:
        scryfall = ScryfallClient(client)
        for _ in days:
            ingest_bulk(scryfall, session_factory, tmp_path, ("oracle_cards",))

    folder = tmp_path / "scryfall" / "oracle_cards"
    assert sorted(path.name for path in folder.iterdir()) == [
        "20261213T220157Z.jsonl.gz",
        "20261214T220157Z.jsonl.gz",
        "20261215T220157Z.jsonl.gz",
    ]
    history = runs(session_factory)
    assert len(history) == 4
    assert history[0].path is None
    assert all(run.path for run in history[1:])
