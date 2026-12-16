from email.utils import parsedate_to_datetime
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from deckbuilder.ingest.http import FetchError, RateLimitedClient
from deckbuilder.ingest.results import DatasetResult
from deckbuilder.ingest.runs import download_if_newer, snapshot_stamp

SOURCE = "spellbook"
DATASET = "variants"
VARIANTS_URL = "https://json.commanderspellbook.com/variants.json.gz"


def ingest_spellbook(
    client: RateLimitedClient, session_factory: sessionmaker[Session], raw_dir: Path
) -> DatasetResult:
    """D14: baixa o `variants.json.gz` quando o `Last-Modified` muda."""
    response = client.request("HEAD", VARIANTS_URL)
    last_modified = response.headers.get("Last-Modified")
    if not last_modified:
        raise FetchError(f"HEAD {VARIANTS_URL} veio sem Last-Modified")
    updated_at = parsedate_to_datetime(last_modified)
    dest = raw_dir / SOURCE / DATASET / f"{snapshot_stamp(updated_at)}.json.gz"
    return download_if_newer(
        client,
        session_factory,
        source=SOURCE,
        dataset=DATASET,
        updated_at=updated_at,
        url=VARIANTS_URL,
        dest=dest,
    )
