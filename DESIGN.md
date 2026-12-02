# Seat holds: design

500 seats open at 10:00 to a large crowd. One seat per person. A hold lasts five minutes unless it is confirmed.

## Pieces

```
 client ──HTTP──▶ FastAPI (stateless, N workers)
                     │  one short transaction per request
                     ▼
                 PostgreSQL
                   events ◀── SELECT … FOR UPDATE   (one writer per event at a time)
                   seats
                   reservations  UNIQUE(event, seat), UNIQUE(event, user)
```

- **FastAPI**: two endpoints, no state of its own. Any number of workers can run.
- **PostgreSQL**: holds every rule. Each hold or confirm locks the event row first, so the opening time, the five-minute expiry and one seat per person are all checked in one place, in a clear order.

## Data

| Table | Fields and constraints |
|---|---|
| `events` | `event_id`, `opens_at` (timestamptz) |
| `seats` | `event_id`, `seat_id`; primary key on both. Seeded 1–500. |
| `reservations` | `hold_id` (UUID), `event_id`, `seat_id`, `user_id`, `status` (`held`/`confirmed`), `expires_at`, `confirmed_at`. FK to `seats`. `UNIQUE(event_id, seat_id)`, `UNIQUE(event_id, user_id)`. CHECK: held ⇔ `confirmed_at` is null. |

A confirmed row is never deleted, so it keeps both unique slots. An expired hold is deleted when someone needs its seat or its user slot. In the demo the request body supplies `user_id`; a real service would take it from the logged-in session.

## Hold: `POST /events/{event_id}/seats/{seat_id}/hold`

1. Begin; `lock_timeout = 2s`; `SELECT … FROM events … FOR UPDATE`.
2. Read `clock_timestamp()` **after** getting the lock. All time checks use this instant, so time spent waiting counts.
3. Unknown event or seat → 404. Before `opens_at` → 403.
4. Delete expired holds (`expires_at <= now`) for this seat or this user.
5. Same user already holds this seat → return that hold, deadline unchanged (safe retry). User has any other reservation, or the seat is taken → 409.
6. Insert a hold with a new UUID, `expires_at = now + 5 min`. Commit, then return 201.

## Confirm: `POST /events/{event_id}/holds/{hold_id}/confirm`

1. Same lock and clock read.
2. Find the row by event, `hold_id` and user. Already confirmed → return the original confirmation (safe retry). Missing or `expires_at <= now` → 409.
3. Set `status = confirmed`, `confirmed_at = now`. Commit, then return 200.

**When expiry is judged:** at the clock read after the lock. A confirm that arrives at 4:59 but gets the lock at 5:01 gets 409. If the lock isn't free within 2 s, or no database connection is free within 2 s, the request gets a **retryable 503** with `Retry-After`. Success is only returned after commit.

**Why `hold_id`:** it names one attempt. A late confirm for an expired hold can't confirm a newer hold on the same seat, even by the same person. If a confirm commits and the response is lost, retrying the same ID returns the original success. The database lock lasts only for the transaction; the five-minute hold is just data.

## The decision I was least sure about

**One lock per event for every hold and confirm.** It makes each transaction easy to reason about and gives competing requests a clear order. The cost: every write for a popular event goes through one queue during the opening burst.

The alternative is finer-grained concurrency: no event lock, and let the unique constraints settle collisions. Unrelated holds would run in parallel, but expired-row cleanup, lock ordering and retries all need more care. I'd revisit the event lock after measuring **lock wait time, request latency and the rate of retryable 503s** during a realistic opening burst. The concurrency test shows the rules hold for the races it runs. How much traffic one hot event can take is **not measured yet**; that's where I stopped.

## With ten times the crowd

- Put a waiting room in front and let people into the purchase flow at a steady rate.
- Keep the seat map off the write path (serve it from a cached snapshot).
- Measure lock wait and transaction throughput under a realistic burst. If the event lock is still the limit at the admitted rate, try the finer-grained version and run it against the same tests.
