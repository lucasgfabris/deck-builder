from collections.abc import Callable
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.ingest import bulk, spellbook
from deckbuilder.ingest.http import FetchError, RateLimitedClient
from deckbuilder.ingest.results import DatasetResult, Outcome
from deckbuilder.ingest.scryfall_client import ScryfallClient


def run_ingest(
    client: RateLimitedClient, session_factory: sessionmaker[Session], data_dir: Path
) -> list[DatasetResult]:
    """Roda as duas fontes. A falha de uma não impede a outra."""
    raw_dir = data_dir / "raw"
    scryfall = ScryfallClient(client)
    steps: list[tuple[str, str, Callable[[], list[DatasetResult]]]] = [
        ("scryfall", "bulk-data", lambda: bulk.ingest_bulk(scryfall, session_factory, raw_dir)),
        (
            spellbook.SOURCE,
            spellbook.DATASET,
            lambda: [spellbook.ingest_spellbook(client, session_factory, raw_dir)],
        ),
    ]
    results: list[DatasetResult] = []
    for source, dataset, step in steps:
        try:
            results.extend(step())
        except FetchError as exc:
            results.append(DatasetResult(source, dataset, Outcome.FAILED, detail=str(exc)))
    return results
