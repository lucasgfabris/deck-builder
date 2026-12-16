from pathlib import Path

import pytest
import respx
from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.ingest.http import FetchError
from deckbuilder.ingest.results import Outcome
from deckbuilder.ingest.spellbook import VARIANTS_URL, ingest_spellbook
from tests.ingest.fakes import make_client

pytestmark = pytest.mark.db

LAST_MODIFIED = "Wed, 16 Dec 2026 00:12:55 GMT"


@respx.mock
def test_downloads_once_per_last_modified(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    respx.head(VARIANTS_URL).respond(headers={"Last-Modified": LAST_MODIFIED})
    file_route = respx.get(VARIANTS_URL).respond(content=b"{}")

    with make_client() as client:
        first = ingest_spellbook(client, session_factory, tmp_path)
        second = ingest_spellbook(client, session_factory, tmp_path)

    assert first.outcome is Outcome.DOWNLOADED
    assert second.outcome is Outcome.UNCHANGED
    assert file_route.call_count == 1
    assert (tmp_path / "spellbook" / "variants" / "20261216T001255Z.json.gz").exists()


@respx.mock
def test_missing_last_modified_fails(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    respx.head(VARIANTS_URL).respond()
    with make_client() as client, pytest.raises(FetchError, match="Last-Modified"):
        ingest_spellbook(client, session_factory, tmp_path)
