from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.ingest.results import DatasetResult, Outcome
from deckbuilder.ingest.runs import download_if_newer, snapshot_stamp
from deckbuilder.ingest.scryfall_client import ScryfallClient

SOURCE = "scryfall"
BULK_TYPES = ("oracle_cards", "default_cards", "rulings", "oracle_tags")


def ingest_bulk(
    scryfall: ScryfallClient,
    session_factory: sessionmaker[Session],
    raw_dir: Path,
    bulk_types: tuple[str, ...] = BULK_TYPES,
) -> list[DatasetResult]:
    items = {item.type: item for item in scryfall.bulk_data_items()}
    results: list[DatasetResult] = []
    for bulk_type in bulk_types:
        item = items.get(bulk_type)
        if item is None:
            results.append(
                DatasetResult(SOURCE, bulk_type, Outcome.FAILED, detail="ausente em /bulk-data")
            )
            continue
        dest = raw_dir / SOURCE / bulk_type / f"{snapshot_stamp(item.updated_at)}.jsonl.gz"
        results.append(
            download_if_newer(
                scryfall.http,
                session_factory,
                source=SOURCE,
                dataset=bulk_type,
                updated_at=item.updated_at,
                url=item.jsonl_download_uri,
                dest=dest,
            )
        )
    return results
