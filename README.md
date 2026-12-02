# Seat holds

500 seats, open at 10:00, one per person, five-minute holds. FastAPI and PostgreSQL. The design is in [DESIGN.md](DESIGN.md).

## Run it

Needs Docker with Compose v2.

```bash
docker compose run --rm --build tests
```

This starts PostgreSQL, waits for its health check, and runs the tests. Expected output (trimmed):

```
collected 4 items

tests/test_concurrency.py::test_competing_requests_keep_the_rules PASSED [ 25%]
tests/test_expiry.py::test_expired_hold_cannot_be_confirmed_or_confirm_its_replacement PASSED [ 50%]
tests/test_expiry.py::test_expired_hold_frees_seat_for_someone_else PASSED [ 75%]
tests/test_single_user.py::test_hold_and_confirm_single_user PASSED      [100%]

========================= 4 passed, 1 warning in 0.31s =========================
```

The one warning is a deprecation notice from inside Starlette's test client, not from this code.

To try the API (the seeded `demo` event has already opened):

```bash
docker compose up --build api
```

```bash
curl -XPOST localhost:8000/events/demo/seats/12/hold -H 'Content-Type: application/json' -d '{"user_id":"alice"}'
curl -XPOST localhost:8000/events/demo/holds/<hold_id>/confirm -H 'Content-Type: application/json' -d '{"user_id":"alice"}'
```

Output from a real run (HTTP status at the end of each line):

```
# alice holds seat 12
{"hold_id":"534ea635-f83c-402d-819e-c50a32e9e646","event_id":"demo","seat_id":12,"user_id":"alice","status":"held","expires_at":"2026-12-02T16:35:05.361025+00:00","confirmed_at":null} 201
# alice retries: same hold, same deadline
{"hold_id":"534ea635-f83c-402d-819e-c50a32e9e646","event_id":"demo","seat_id":12,"user_id":"alice","status":"held","expires_at":"2026-12-02T16:35:05.361025+00:00","confirmed_at":null} 200
# bob tries seat 12
{"detail":"seat is not available"} 409
# alice confirms
{"hold_id":"534ea635-f83c-402d-819e-c50a32e9e646","event_id":"demo","seat_id":12,"user_id":"alice","status":"confirmed","expires_at":"2026-12-02T16:35:05.361025+00:00","confirmed_at":"2026-12-02T16:30:05.407012+00:00"} 200
# seat that doesn't exist
{"detail":"unknown seat"} 404
```

Clean up with `docker compose down -v`.

## Layout

| Path | What |
|---|---|
| `db/schema.sql` | Tables and constraints |
| `app/db.py` | Connection, the single init path (schema + seed) |
| `app/reservations.py` | Hold and confirm: the whole reservation logic |
| `app/main.py` | The two HTTP endpoints |
| `tests/` | The tests below |

## Tests

| Test | Checks |
|---|---|
| `test_single_user.py` | Through HTTP: rejected before opening; hold; retry returns the same hold and deadline; others get 409; confirm; retry returns the same confirmation. |
| `test_concurrency.py` | 20 threads, each with its own DB connection, released together by a barrier. 20 people race for seat 1, then one new person races for seats 2–21. Each race has exactly 1 winner and 19 × 409. Both winners confirm; PostgreSQL holds 2 confirmed rows with distinct seats and people. |
| `test_expiry.py` | Backdates a hold's deadline in the DB (no sleeping). The expired hold can't be confirmed; re-holding gives a new `hold_id`; the old ID still gets 409; the new one confirms. Also, an expired hold frees the seat for someone else. |

## How I checked my own work

- Ran the concurrency test 10 times in a row: 10 passes (`1 passed in 0.16s` … `1 passed in 0.22s`).
- Removed `FOR UPDATE` from the event lock and reran it 3 times: `1 failed` every time. The unique constraints still stopped a seat being sold twice, but losers got a database error (500) instead of a clean 409. So the test does depend on the lock.
- Ran the API with `docker compose up api` and used curl to hold, retry the hold, get a 409 for a second person, confirm, and get a 404 for seat 999.

## Where I stopped and what I'd change

- I didn't measure throughput. The open question is how long requests wait on the event lock during the 10:00 burst. That decides whether the per-event lock stays (see DESIGN.md).
- I'd change one thing next: add a load run that records lock wait time, latency and 503 rate at the opening, before changing the locking.
- Demo shortcuts: `user_id` comes from the request body rather than a login, and the Compose file holds local-only database credentials.
