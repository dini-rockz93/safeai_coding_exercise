"""The five-minute lifecycle, without sleeping: backdate the deadline in the DB."""

import pytest

from app import reservations


def expire(conn, hold_id):
    conn.execute(
        "UPDATE reservations SET expires_at = clock_timestamp() - interval '1 second' "
        "WHERE hold_id = %s",
        (hold_id,),
    )


def test_expired_hold_cannot_be_confirmed_or_confirm_its_replacement(conn, make_event):
    event = make_event()

    first, _ = reservations.hold(conn, event, 42, "carol")
    expire(conn, first["hold_id"])

    # Confirmation enforces the deadline.
    with pytest.raises(reservations.Conflict):
        reservations.confirm(conn, event, first["hold_id"], "carol")

    # The seat (and Carol) are free again; a new hold gets a new id.
    second, created = reservations.hold(conn, event, 42, "carol")
    assert created and second["hold_id"] != first["hold_id"]

    # A stale confirmation can't confirm the replacement hold.
    with pytest.raises(reservations.Conflict):
        reservations.confirm(conn, event, first["hold_id"], "carol")

    confirmed = reservations.confirm(conn, event, second["hold_id"], "carol")
    assert confirmed["status"] == "confirmed" and confirmed["seat_id"] == 42


def test_expired_hold_frees_seat_for_someone_else(conn, make_event):
    event = make_event()
    first, _ = reservations.hold(conn, event, 9, "dave")
    with pytest.raises(reservations.Conflict):
        reservations.hold(conn, event, 9, "erin")

    expire(conn, first["hold_id"])
    taken, created = reservations.hold(conn, event, 9, "erin")
    assert created and taken["user_id"] == "erin"
