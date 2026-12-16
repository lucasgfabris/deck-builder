from collections.abc import Iterator
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from deckbuilder.ingest.http import RateLimitedClient

API_BASE = "https://api.scryfall.com"


class BulkDataItem(BaseModel):
    type: str
    updated_at: datetime
    jsonl_download_uri: str
    compressed_size: int | None = None


class ScryfallClient:
    def __init__(self, http: RateLimitedClient) -> None:
        self.http = http

    def bulk_data_items(self) -> list[BulkDataItem]:
        payload = self.http.get_json(f"{API_BASE}/bulk-data")
        return [BulkDataItem.model_validate(item) for item in payload["data"]]

    def iter_pages(self, path: str) -> Iterator[list[dict[str, Any]]]:
        url: str | None = f"{API_BASE}{path}"
        while url:
            page = self.http.get_json(url)
            yield page["data"]
            url = page.get("next_page") if page.get("has_more") else None
