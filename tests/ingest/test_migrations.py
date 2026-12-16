import uuid
from typing import Any

import pytest
import respx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.db.models import ScryfallMigration
from deckbuilder.ingest.migrations import ingest_migrations
from deckbuilder.ingest.results import Outcome
from deckbuilder.ingest.scryfall_client import ScryfallClient
from tests.ingest.fakes import make_client

pytestmark = pytest.mark.db

PAGE_1 = "https://api.scryfall.com/migrations"
PAGE_2 = "https://api.scryfall.com/migrations?page=2"


def migration(performed_at: str, strategy: str = "merge") -> dict[str, Any]:
    return {
        "object": "migration",
        "id": str(uuid.uuid4()),
        "performed_at": performed_at,
        "migration_strategy": strategy,
        "old_scryfall_id": str(uuid.uuid4()),
        "new_scryfall_id": str(uuid.uuid4()) if strategy == "merge" else None,
        "note": None,
    }


def page(items: list[dict[str, Any]], next_page: str | None = None) -> dict[str, Any]:
    return {
        "object": "list",
        "has_more": next_page is not None,
        "next_page": next_page,
        "data": items,
    }


def stored(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(ScryfallMigration)) or 0


@respx.mock
def test_first_run_reads_all_pages(session_factory: sessionmaker[Session]) -> None:
    respx.get(PAGE_2).respond(json=page([migration("2026-10-01", "delete")]))
    respx.get(PAGE_1).respond(json=page([migration("2026-11-12"), migration("2026-11-10")], PAGE_2))

    with make_client() as client:
        result = ingest_migrations(ScryfallClient(client), session_factory)

    assert result.outcome is Outcome.DOWNLOADED
    assert result.detail == "3 novas"
    assert stored(session_factory) == 3


@respx.mock
def test_next_run_stops_at_known_dates_and_skips_duplicates(
    session_factory: sessionmaker[Session],
) -> None:
    known = migration("2026-11-12")
    page_2 = respx.get(PAGE_2).respond(json=page([migration("2026-01-01")]))
    respx.get(PAGE_1).mock(
        side_effect=[
            respx.MockResponse(json=page([known])),
            respx.MockResponse(
                json=page([migration("2026-12-01"), known, migration("2026-11-01")], PAGE_2)
            ),
        ]
    )

    with make_client() as client:
        scryfall = ScryfallClient(client)
        ingest_migrations(scryfall, session_factory)
        result = ingest_migrations(scryfall, session_factory)

    assert result.detail == "2 novas"
    assert stored(session_factory) == 3
    assert page_2.call_count == 0


@respx.mock
def test_nothing_new_is_unchanged(session_factory: sessionmaker[Session]) -> None:
    known = migration("2026-11-12")
    respx.get(PAGE_1).respond(json=page([known]))

    with make_client() as client:
        scryfall = ScryfallClient(client)
        ingest_migrations(scryfall, session_factory)
        result = ingest_migrations(scryfall, session_factory)

    assert result.outcome is Outcome.UNCHANGED
    assert result.detail == "0 novas"
