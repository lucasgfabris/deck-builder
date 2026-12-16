import pytest
from sqlalchemy import text

from deckbuilder.db.session import get_engine


@pytest.mark.db
def test_pgvector_extension_is_enabled() -> None:
    with get_engine().connect() as conn:
        version = conn.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar_one_or_none()
    assert version is not None, "rode `uv run alembic upgrade head`"
