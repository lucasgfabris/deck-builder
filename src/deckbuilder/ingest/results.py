from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Outcome(StrEnum):
    DOWNLOADED = "downloaded"
    UNCHANGED = "unchanged"
    FAILED = "failed"


@dataclass(frozen=True)
class DatasetResult:
    source: str
    dataset: str
    outcome: Outcome
    updated_at: datetime | None = None
    size_bytes: int | None = None
    detail: str | None = None
