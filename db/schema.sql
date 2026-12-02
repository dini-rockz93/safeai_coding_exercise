-- One event, its seats, and every hold/confirmation against them.
-- Idempotent: safe to run on every start.

CREATE TABLE IF NOT EXISTS events (
    event_id  text PRIMARY KEY,
    opens_at  timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS seats (
    event_id  text NOT NULL REFERENCES events (event_id),
    seat_id   integer NOT NULL,
    PRIMARY KEY (event_id, seat_id)
);

CREATE TABLE IF NOT EXISTS reservations (
    hold_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_id      text NOT NULL,
    seat_id       integer NOT NULL,
    user_id       text NOT NULL,
    status        text NOT NULL CHECK (status IN ('held', 'confirmed')),
    expires_at    timestamptz NOT NULL,
    confirmed_at  timestamptz,
    FOREIGN KEY (event_id, seat_id) REFERENCES seats (event_id, seat_id),
    -- A seat is in at most one reservation; a person has at most one.
    -- Confirmed rows are never deleted, so they keep both slots forever.
    UNIQUE (event_id, seat_id),
    UNIQUE (event_id, user_id),
    -- held <=> no confirmation timestamp
    CHECK ((status = 'held') = (confirmed_at IS NULL))
);
