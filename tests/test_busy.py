"""When no database connection is free in time, the API says "retry", not 500."""

from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from app import main
from app.db import CONNECT_KWARGS, DATABASE_URL


def test_pool_exhaustion_returns_retryable_503(make_event, monkeypatch):
    event = make_event()
    tiny = ConnectionPool(
        DATABASE_URL, kwargs=CONNECT_KWARGS, min_size=1, max_size=1, timeout=0.2, open=True
    )
    try:
        with TestClient(main.app) as client:
            monkeypatch.setattr(main, "pool", tiny)
            with tiny.connection():  # take the only connection
                r = client.post(f"/events/{event}/seats/3/hold", json={"user_id": "frank"})
            assert r.status_code == 503
            assert r.headers["Retry-After"] == "1"

            # Once a connection is free again, the same request succeeds.
            r = client.post(f"/events/{event}/seats/3/hold", json={"user_id": "frank"})
            assert r.status_code == 201
    finally:
        tiny.close()
