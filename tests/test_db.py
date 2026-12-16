import pytest
from sqlalchemy import Engine, text

pytestmark = pytest.mark.db


def test_pgvector_extension_is_enabled(db_engine: Engine) -> None:
    with db_engine.connect() as conn:
        version = conn.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
    assert version is not None
