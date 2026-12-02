"""Test 2: competing requests, each on its own database connection.

Every worker connects *before* the barrier, so no worker can be stuck waiting
for a connection while the others wait for it at the barrier.
"""

import threading

from app import reservations
from app.db import connect

WORKERS = 20
TIMEOUT = 15


def race(event_id, attempts):
    """Run hold(event_id, seat, user) for each (seat, user) at the same instant.

    Returns a list of ("ok", row) / ("conflict", detail); any other exception fails.
    """
    barrier = threading.Barrier(len(attempts), timeout=TIMEOUT)
    results = [None] * len(attempts)

    def worker(i, seat_id, user_id):
        try:
            conn = connect()
        except BaseException as exc:
            barrier.abort()
            results[i] = ("error", exc)
            return
        try:
            barrier.wait()
            row, _ = reservations.hold(conn, event_id, seat_id, user_id)
            results[i] = ("ok", row)
        except reservations.Conflict as exc:
            results[i] = ("conflict", exc.detail)
        except BaseException as exc:
            results[i] = ("error", exc)
        finally:
            conn.close()

    threads = [
        threading.Thread(target=worker, args=(i, seat, user), daemon=True)
        for i, (seat, user) in enumerate(attempts)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(TIMEOUT)
    assert not any(t.is_alive() for t in threads), "a worker hung"

    errors = [r[1] for r in results if r[0] == "error"]
    if errors:
        raise errors[0]
    return results


def outcome(results):
    wins = [r[1] for r in results if r[0] == "ok"]
    conflicts = [r for r in results if r[0] == "conflict"]
    return wins, conflicts


def test_competing_requests_keep_the_rules(conn, make_event):
    event = make_event()

    # (a) 20 different people race for seat 1.
    wins_a, conflicts_a = outcome(race(event, [(1, f"user-{i}") for i in range(WORKERS)]))
    assert len(wins_a) == 1 and len(conflicts_a) == WORKERS - 1

    # (b) one new person races for seats 2..21 at once.
    wins_b, conflicts_b = outcome(race(event, [(s, "greedy") for s in range(2, 2 + WORKERS)]))
    assert len(wins_b) == 1 and len(conflicts_b) == WORKERS - 1

    for win in wins_a + wins_b:
        reservations.confirm(conn, event, win["hold_id"], win["user_id"])

    rows = conn.execute(
        "SELECT seat_id, user_id, status FROM reservations WHERE event_id = %s",
        (event,),
    ).fetchall()
    assert len(rows) == 2
    assert all(r["status"] == "confirmed" for r in rows)
    assert len({r["seat_id"] for r in rows}) == 2
    assert len({r["user_id"] for r in rows}) == 2
    assert {r["seat_id"] for r in rows if r["user_id"] == "greedy"} <= set(range(2, 22))
    assert [r["seat_id"] for r in rows if r["user_id"] != "greedy"] == [1]
