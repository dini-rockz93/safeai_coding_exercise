import uuid

import pytest

from app.db import connect, create_event, init_db


@pytest.fixture(scope="session", autouse=True)
def _schema():
    init_db()


@pytest.fixture
def conn():
    with connect() as c:
        yield c


@pytest.fixture
def make_event(conn):
    """Create a fresh event whose opening time is relative to the *database* clock."""

    def _make(opens_in: str = "-1 hour") -> str:
        event_id = f"test-{uuid.uuid4().hex[:8]}"
        opens_at = conn.execute(
            "SELECT now() + %s::interval AS t", (opens_in,)
        ).fetchone()["t"]
        create_event(conn, event_id, opens_at)
        return event_id

    return _make
