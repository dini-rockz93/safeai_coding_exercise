from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import BaseModel

from app import reservations
from app.db import CONNECT_KWARGS, DATABASE_URL, init_db

# How long a request waits for a free connection before giving up with a
# retryable 503. Kept short, like the event lock_timeout, so a burst sheds load
# instead of piling up requests.
POOL_TIMEOUT_SECONDS = 2.0

pool: ConnectionPool | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool
    init_db()
    pool = ConnectionPool(
        DATABASE_URL,
        kwargs=CONNECT_KWARGS,
        min_size=1,
        max_size=10,
        timeout=POOL_TIMEOUT_SECONDS,
        open=True,
    )
    yield
    pool.close()


app = FastAPI(title="Seat holds", lifespan=lifespan)


class UserBody(BaseModel):
    # Demo only: a deployed service would take this from the authenticated session.
    user_id: str


@app.exception_handler(reservations.ReservationError)
def reservation_error(_: Request, exc: reservations.ReservationError):
    headers = {"Retry-After": "1"} if isinstance(exc, reservations.Busy) else None
    return JSONResponse({"detail": exc.detail}, exc.status_code, headers=headers)


@app.exception_handler(PoolTimeout)
def pool_timeout(_: Request, exc: PoolTimeout):
    # No free database connection in time: same retryable answer as lock contention.
    return JSONResponse(
        {"detail": "service is busy, retry shortly"}, 503, headers={"Retry-After": "1"}
    )


@app.post("/events/{event_id}/seats/{seat_id}/hold")
def hold_seat(event_id: str, seat_id: int, body: UserBody, response: Response):
    with pool.connection() as conn:
        row, created = reservations.hold(conn, event_id, seat_id, body.user_id)
    response.status_code = 201 if created else 200
    return row


@app.post("/events/{event_id}/holds/{hold_id}/confirm")
def confirm_hold(event_id: str, hold_id: UUID, body: UserBody):
    with pool.connection() as conn:
        return reservations.confirm(conn, event_id, hold_id, body.user_id)
