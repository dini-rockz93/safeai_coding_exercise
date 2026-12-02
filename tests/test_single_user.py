"""Test 1: one person, through the HTTP API, end to end."""

from fastapi.testclient import TestClient

from app.main import app


def test_hold_and_confirm_single_user(make_event):
    not_open = make_event(opens_in="1 hour")
    event = make_event(opens_in="-1 minute")
    alice = {"user_id": "alice"}

    with TestClient(app) as client:
        # Before opening: rejected.
        r = client.post(f"/events/{not_open}/seats/7/hold", json=alice)
        assert r.status_code == 403

        # Unknown seat: 404.
        assert client.post(f"/events/{event}/seats/501/hold", json=alice).status_code == 404

        # Hold.
        r = client.post(f"/events/{event}/seats/7/hold", json=alice)
        assert r.status_code == 201, r.text
        held = r.json()
        assert held["status"] == "held" and held["seat_id"] == 7

        # Retry returns the same hold with the same deadline.
        r = client.post(f"/events/{event}/seats/7/hold", json=alice)
        assert r.status_code == 200
        assert r.json()["hold_id"] == held["hold_id"]
        assert r.json()["expires_at"] == held["expires_at"]

        # Someone else can't take it; Alice can't take a second seat.
        assert client.post(f"/events/{event}/seats/7/hold", json={"user_id": "bob"}).status_code == 409
        assert client.post(f"/events/{event}/seats/8/hold", json=alice).status_code == 409

        # Confirm.
        url = f"/events/{event}/holds/{held['hold_id']}/confirm"
        r = client.post(url, json=alice)
        assert r.status_code == 200, r.text
        confirmed = r.json()
        assert confirmed["status"] == "confirmed" and confirmed["confirmed_at"]

        # Retry returns the original confirmation.
        r = client.post(url, json=alice)
        assert r.status_code == 200
        assert r.json() == confirmed

        # Only the holder can confirm.
        assert client.post(url, json={"user_id": "bob"}).status_code == 409
