from pathlib import Path

import pytest

from deckbuilder.config import Settings


def test_env_overrides_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db:5432/x")
    monkeypatch.setenv("DATA_DIR", "/tmp/dados")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.database_url == "postgresql+psycopg://u:p@db:5432/x"
    assert settings.data_dir == Path("/tmp/dados")
    assert settings.anthropic_api_key is None
