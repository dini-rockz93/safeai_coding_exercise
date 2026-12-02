"""Hold and confirm, each as one PostgreSQL transaction serialized per event.

Every operation:
  1. BEGIN, with a short lock_timeout
  2. SELECT ... FROM events ... FOR UPDATE   (one writer per event at a time)
  3. read clock_timestamp() *after* the lock, so time spent waiting counts.
     Opening time and expiry are judged against this instant: a request that
     arrived before a hold expired but got the lock after it gets 409.
  4. decide, write, COMMIT. The caller only sees success after commit.
"""

from uuid import UUID

import psycopg
from psycopg import errors

HOLD_DURATION = "5 minutes"
LOCK_TIMEOUT = "2s"


class ReservationError(Exception):
    status_code = 400

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class NotFound(ReservationError):
    status_code = 404


class NotOpen(ReservationError):
    status_code = 403


class Conflict(ReservationError):
    status_code = 409


class Busy(ReservationError):
    """Lock wait exceeded lock_timeout. Safe to retry."""

    status_code = 503


RESERVATION_COLUMNS = (
    "hold_id, event_id, seat_id, user_id, status, expires_at, confirmed_at"
)


def _lock_event(conn: psycopg.Connection, event_id: str):
    """Lock the event row and return (opens_at, now) using the DB clock."""
    conn.execute(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'")
    try:
        event = conn.execute(
            "SELECT opens_at FROM events WHERE event_id = %s FOR UPDATE",
            (event_id,),
        ).fetchone()
    except errors.LockNotAvailable:
        raise Busy("event is busy, retry shortly")
    if event is None:
        raise NotFound("unknown event")
    now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    return event["opens_at"], now


def hold(conn: psycopg.Connection, event_id: str, seat_id: int, user_id: str):
    """Returns (reservation, created). created=False means an idempotent retry."""
    with conn.transaction():
        opens_at, now = _lock_event(conn, event_id)

        seat = conn.execute(
            "SELECT 1 FROM seats WHERE event_id = %s AND seat_id = %s",
            (event_id, seat_id),
        ).fetchone()
        if seat is None:
            raise NotFound("unknown seat")
        if now < opens_at:
            raise NotOpen(f"sales open at {opens_at.isoformat()}")

        # Expired holds in our way become reusable. Confirmed rows never are.
        conn.execute(
            "DELETE FROM reservations "
            "WHERE event_id = %s AND status = 'held' AND expires_at <= %s "
            "  AND (seat_id = %s OR user_id = %s)",
            (event_id, now, seat_id, user_id),
        )

        mine = conn.execute(
            f"SELECT {RESERVATION_COLUMNS} FROM reservations "
            "WHERE event_id = %s AND user_id = %s",
            (event_id, user_id),
        ).fetchone()
        if mine is not None:
            if mine["seat_id"] == seat_id and mine["status"] == "held":
                return mine, False  # retry: same hold, deadline unchanged
            raise Conflict("you already have a seat for this event")

        taken = conn.execute(
            "SELECT 1 FROM reservations WHERE event_id = %s AND seat_id = %s",
            (event_id, seat_id),
        ).fetchone()
        if taken is not None:
            raise Conflict("seat is not available")

        created = conn.execute(
            "INSERT INTO reservations (event_id, seat_id, user_id, status, expires_at) "
            f"VALUES (%s, %s, %s, 'held', %s + interval '{HOLD_DURATION}') "
            f"RETURNING {RESERVATION_COLUMNS}",
            (event_id, seat_id, user_id, now),
        ).fetchone()
    return created, True  # committed


def confirm(conn: psycopg.Connection, event_id: str, hold_id: UUID, user_id: str):
    with conn.transaction():
        _, now = _lock_event(conn, event_id)

        row = conn.execute(
            f"SELECT {RESERVATION_COLUMNS} FROM reservations "
            "WHERE event_id = %s AND hold_id = %s AND user_id = %s",
            (event_id, hold_id, user_id),
        ).fetchone()
        if row is None:
            raise Conflict("hold not found (expired and released, or never existed)")
        if row["status"] == "confirmed":
            return row  # retry: original confirmation
        if row["expires_at"] <= now:
            raise Conflict("hold has expired")

        confirmed = conn.execute(
            "UPDATE reservations SET status = 'confirmed', confirmed_at = %s "
            f"WHERE hold_id = %s RETURNING {RESERVATION_COLUMNS}",
            (now, hold_id),
        ).fetchone()
    return confirmed  # committed
