import os
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://seats:seats@localhost:5432/seats"
)
SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema.sql"

DEMO_EVENT_ID = "demo"
# Explicit, already-passed opening time so the demo works immediately.
# The "not before opens_at" rule is still enforced in code.
DEMO_OPENS_AT = "2026-12-01 10:00:00 Europe/London"
SEAT_COUNT = 500

CONNECT_KWARGS = {"autocommit": True, "row_factory": dict_row}


def connect() -> psycopg.Connection:
    """A connection where each `with conn.transaction():` is one real transaction."""
    return psycopg.connect(DATABASE_URL, **CONNECT_KWARGS)


def create_event(conn, event_id: str, opens_at: datetime | str, seats: int = SEAT_COUNT):
    """Idempotent: an existing event keeps its opens_at."""
    with conn.transaction():
        conn.execute(
            "INSERT INTO events (event_id, opens_at) VALUES (%s, %s) "
            "ON CONFLICT (event_id) DO NOTHING",
            (event_id, opens_at),
        )
        conn.execute(
            "INSERT INTO seats (event_id, seat_id) "
            "SELECT %s, n FROM generate_series(1, %s) AS n "
            "ON CONFLICT DO NOTHING",
            (event_id, seats),
        )


def init_db() -> None:
    """The one initialization path: schema, then demo seed. Used by the API and tests."""
    with connect() as conn:
        with conn.transaction():
            # The API and the test runner may start at the same moment.
            conn.execute("SELECT pg_advisory_xact_lock(42)")
            conn.execute(SCHEMA.read_text())
        create_event(conn, DEMO_EVENT_ID, DEMO_OPENS_AT)
