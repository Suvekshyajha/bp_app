"""Checklist lists: creating one, and ticking a record off."""

import grpc
import pytest

import chat_client
import records
from conftest import ChatServiceError
from rate_limit import SlidingWindowRateLimiter

RECORD_ID = "aaaaaaaa-2222-3333-4444-555555555555"
OTHER_ID = "99999999-2222-3333-4444-555555555555"


@pytest.fixture
def calls(app, monkeypatch):
    app.include_router(records.router, prefix="/api")
    monkeypatch.setattr(records, "records_limiter", SlidingWindowRateLimiter(1000, 60))
    seen = []

    async def create_tracker_list(user_id, name, kind, **more):
        seen.append(("create", user_id, name, kind, more))
        return {"id": "l1", "name": name, "kind": kind, "is_default": False, "count": 0, "checklist": bool(more.get("checklist"))}

    async def set_record_done(user_id, record_id, done):
        seen.append(("done", user_id, record_id, done))
        if record_id == OTHER_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "Record not found.")
        return {"id": record_id, "amount": "60", "unit": "", "category": "milk", "entry_date": "2026-12-05", "list_id": "l1", "done": done}

    monkeypatch.setattr(chat_client, "create_tracker_list", create_tracker_list, raising=False)
    monkeypatch.setattr(chat_client, "set_record_done", set_record_done, raising=False)

    return seen


def test_ticking_needs_a_login(client, calls):
    assert client.put(f"/api/records/{RECORD_ID}/done", json={"done": True}).status_code == 401
    assert calls == []


def test_ticking_a_record_passes_the_session_user_and_returns_it(logged_in, calls, user):
    reply = logged_in.put(f"/api/records/{RECORD_ID}/done", json={"done": True})

    assert reply.status_code == 200 and reply.json()["done"] is True
    assert calls == [("done", user.id, RECORD_ID, True)]


def test_unticking_sends_false(logged_in, calls, user):
    logged_in.put(f"/api/records/{RECORD_ID}/done", json={"done": False})

    assert calls == [("done", user.id, RECORD_ID, False)]


@pytest.mark.parametrize("body", [{}, {"done": "maybe"}, {"done": None}])
def test_a_bad_tick_is_refused_before_the_service(logged_in, calls, body):
    assert logged_in.put(f"/api/records/{RECORD_ID}/done", json=body).status_code == 422
    assert calls == []


def test_another_users_record_is_not_found_and_a_bad_id_is_refused(logged_in, calls):
    assert logged_in.put(f"/api/records/{OTHER_ID}/done", json={"done": True}).status_code == 404
    assert logged_in.put("/api/records/nonsense/done", json={"done": True}).status_code == 422


def test_a_checklist_list_is_created_with_the_flag_only_when_asked(logged_in, calls, user):
    on = logged_in.post("/api/records/lists", json={"name": "Groceries", "kind": "spending", "checklist": True})
    off = logged_in.post("/api/records/lists", json={"name": "Trips", "kind": "spending"})

    assert on.status_code == 201 and on.json()["checklist"] is True
    assert off.status_code == 201
    assert calls == [("create", user.id, "Groceries", "spending", {"checklist": True}), ("create", user.id, "Trips", "spending", {})]


def test_a_workout_checklist_is_refused(logged_in, calls):
    reply = logged_in.post("/api/records/lists", json={"name": "Gym", "kind": "workout", "checklist": True})

    assert reply.status_code == 422 and calls == []
