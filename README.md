# Seat holds

500 seats, open at 10:00, one per person, five-minute holds. FastAPI and PostgreSQL. The design is in [DESIGN.md](DESIGN.md).

## Run it

Needs Docker with Compose v2. Run every command from the repository root (the folder with `docker-compose.yml`); elsewhere Compose says `no configuration file provided`.

```bash
docker compose run --rm --build tests
```

This starts PostgreSQL, waits for its health check, and runs the tests. Expected output (trimmed):

```
collected 5 items

tests/test_busy.py::test_pool_exhaustion_returns_retryable_503 PASSED    [ 20%]
tests/test_concurrency.py::test_competing_requests_keep_the_rules PASSED [ 40%]
tests/test_expiry.py::test_expired_hold_cannot_be_confirmed_or_confirm_its_replacement PASSED [ 60%]
tests/test_expiry.py::test_expired_hold_frees_seat_for_someone_else PASSED [ 80%]
tests/test_single_user.py::test_hold_and_confirm_single_user PASSED      [100%]

========================= 5 passed, 1 warning in 0.63s =========================
```

The one warning is a deprecation notice from inside Starlette's test client, not from this code.

To try the API (the seeded `demo` event has already opened):

```bash
docker compose up -d --build --wait api
```

Hold a seat. This prints the response and keeps its `hold_id` in a shell variable:

```bash
RESPONSE=$(curl -s -XPOST 'localhost:8000/events/demo/seats/12/hold' -H 'Content-Type: application/json' -d '{"user_id":"alice"}'); echo "$RESPONSE"; HOLD_ID=$(printf '%s' "$RESPONSE" | sed -nE 's/.*"hold_id":"([^"]+)".*/\1/p'); echo "HOLD_ID=$HOLD_ID"
```

If the response is empty, the API isn't running yet. If it says `seat is not available` or `you already have a seat`, the demo data is left from an earlier run: use another seat number and `user_id`, or reset with `docker compose down -v`.

Confirm it:

```bash
curl -s -XPOST "localhost:8000/events/demo/holds/${HOLD_ID}/confirm" -H 'Content-Type: application/json' -d '{"user_id":"alice"}'
```

A terminal session running exactly the three commands above (build log trimmed):

```
% docker compose up -d --build --wait api
[+] up 4/4
 ✔ Image safeai_coding_exercise-api       Built
 ✔ Network safeai_coding_exercise_default Created
 ✔ Container safeai_coding_exercise-db-1  Healthy
 ✔ Container safeai_coding_exercise-api-1 Healthy

% RESPONSE=$(curl -s -XPOST 'localhost:8000/events/demo/seats/12/hold' -H 'Content-Type: application/json' -d '{"user_id":"alice"}'); echo "$RESPONSE"; HOLD_ID=$(printf '%s' "$RESPONSE" | sed -nE 's/.*"hold_id":"([^"]+)".*/\1/p'); echo "HOLD_ID=$HOLD_ID"
{"hold_id":"46c85568-600a-4749-b485-040e6a70ab09","event_id":"demo","seat_id":12,"user_id":"alice","status":"held","expires_at":"2026-12-02T16:47:15.679641+00:00","confirmed_at":null}
HOLD_ID=46c85568-600a-4749-b485-040e6a70ab09

% curl -s -XPOST "localhost:8000/events/demo/holds/${HOLD_ID}/confirm" -H 'Content-Type: application/json' -d '{"user_id":"alice"}'
{"hold_id":"46c85568-600a-4749-b485-040e6a70ab09","event_id":"demo","seat_id":12,"user_id":"alice","status":"confirmed","expires_at":"2026-12-02T16:47:15.679641+00:00","confirmed_at":"2026-12-02T16:42:30.655428+00:00"}
```

The confirm landed at 16:42:30, inside the five-minute window that ends at 16:47:15.

Screenshot of the same session:

![Terminal: docker compose up, then hold and confirm seat 12 for alice](docs/terminal-session.webp)

Other cases from an earlier run (HTTP status at the end of each line):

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

### Checking the database by hand

The API replies are one half; the row in PostgreSQL is the other. Starting from an empty database, this session holds seat 12, checks the row, confirms, checks the row again, then tries two requests that must be refused (build log trimmed):

```
% docker compose down -v
 ✔ Container safeai_coding_exercise-api-1 Removed
 ✔ Container safeai_coding_exercise-db-1  Removed
 ✔ Network safeai_coding_exercise_default Removed

% docker compose up -d --build --wait
 ✔ Image safeai_coding_exercise-api       Built
 ✔ Network safeai_coding_exercise_default Created
 ✔ Container safeai_coding_exercise-db-1  Healthy
 ✔ Container safeai_coding_exercise-api-1 Healthy

% RESPONSE=$(curl -s -XPOST 'localhost:8000/events/demo/seats/12/hold' -H 'Content-Type: application/json' -d '{"user_id":"alice"}'); echo "$RESPONSE"; HOLD_ID=$(printf '%s' "$RESPONSE" | sed -nE 's/.*"hold_id":"([^"]+)".*/\1/p'); echo "HOLD_ID=$HOLD_ID"
{"hold_id":"8a756d5f-ef12-4fda-ba24-9d897d21fb47","event_id":"demo","seat_id":12,"user_id":"alice","status":"held","expires_at":"2026-12-02T16:50:31.634295+00:00","confirmed_at":null}
HOLD_ID=8a756d5f-ef12-4fda-ba24-9d897d21fb47

% docker compose exec db psql -U seats -d seats -c "SELECT seat_id, user_id, status, expires_at, confirmed_at FROM reservations WHERE event_id = 'demo';"
 seat_id | user_id | status |          expires_at           | confirmed_at
---------+---------+--------+-------------------------------+--------------
      12 | alice   | held   | 2026-12-02 16:50:31.634295+00 |
(1 row)

% curl -s -XPOST "localhost:8000/events/demo/holds/${HOLD_ID}/confirm" -H 'Content-Type: application/json' -d '{"user_id":"alice"}'
{"hold_id":"8a756d5f-ef12-4fda-ba24-9d897d21fb47","event_id":"demo","seat_id":12,"user_id":"alice","status":"confirmed","expires_at":"2026-12-02T16:50:31.634295+00:00","confirmed_at":"2026-12-02T16:45:44.970736+00:00"}

% docker compose exec db psql -U seats -d seats -c "SELECT seat_id, user_id, status, expires_at, confirmed_at FROM reservations WHERE event_id = 'demo';"
 seat_id | user_id |  status   |          expires_at           |         confirmed_at
---------+---------+-----------+-------------------------------+-------------------------------
      12 | alice   | confirmed | 2026-12-02 16:50:31.634295+00 | 2026-12-02 16:45:44.970736+00
(1 row)

% curl -s -w ' %{http_code}\n' -XPOST 'localhost:8000/events/demo/seats/12/hold' -H 'Content-Type: application/json' -d '{"user_id":"bob"}'
{"detail":"seat is not available"} 409

% curl -s -w ' %{http_code}\n' -XPOST 'localhost:8000/events/demo/seats/13/hold' -H 'Content-Type: application/json' -d '{"user_id":"alice"}'
{"detail":"you already have a seat for this event"} 409
```

What it shows:

| Check | Result |
|---|---|
| Hold | `held`, deadline five minutes out (16:50:31) |
| Row after hold | seat 12, alice, `held`, no `confirmed_at` |
| Confirm | `confirmed`, same `hold_id`, at 16:45:44 (before the deadline) |
| Row after confirm | same row, now `confirmed` with `confirmed_at` set |
| Bob tries seat 12 | 409 `seat is not available` |
| Alice tries seat 13 | 409 `you already have a seat for this event` |

The table still has one row at the end, so neither refused request wrote anything.

Screenshots of the same session, starting from a clean `docker compose down -v`:

![Terminal: docker compose down -v removes containers and network, then docker compose up starts again](docs/fresh-start.png)

![Terminal: hold seat 12, check the row is held, confirm, check the row is confirmed, then bob and alice are refused with 409](docs/db-check-session.webp)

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
| `test_busy.py` | With every database connection taken, a hold gets a retryable 503 with `Retry-After` (not a 500); once a connection frees up, the same request succeeds. |

## How I checked my own work

- Ran the concurrency test 10 times in a row: 10 passes (`1 passed in 0.16s` … `1 passed in 0.22s`).
- Removed `FOR UPDATE` from the event lock and reran it 3 times: `1 failed` every time. The unique constraints still stopped a seat being sold twice, but losers got a database error (500) instead of a clean 409. So the test does depend on the lock.
- Removed the pool-timeout handler and reran `test_busy.py`: it failed, so that test depends on the handler.
- Ran the API with `docker compose up api` and used curl to hold, retry the hold, get a 409 for a second person, confirm, and get a 404 for seat 999.
- From an empty database, held and confirmed seat 12 and checked the row in PostgreSQL after each step (`held`, then `confirmed`), then checked that bob (seat 12) and alice (seat 13) both got 409 and nothing extra was written. See [Checking the database by hand](#checking-the-database-by-hand).
- Pasted the README's hold and confirm commands into zsh exactly as written: the hold printed a `hold_id` and the confirm returned `"status":"confirmed"`.

## Where I stopped and what I'd change

- I didn't measure throughput. The open question is how long requests wait on the event lock during the 10:00 burst. That decides whether the per-event lock stays (see DESIGN.md).
- I'd change one thing next: add a load run that records lock wait time, latency and 503 rate at the opening, before changing the locking.
- Demo shortcuts: `user_id` comes from the request body rather than a login, and the Compose file holds local-only database credentials.
