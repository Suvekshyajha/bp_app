"""The tracker list endpoints check the login and pass on to the chat service."""

import grpc
import pytest

import chat_client
import records
from conftest import ChatServiceError
from rate_limit import SlidingWindowRateLimiter

LIST_ID = "11111111-2222-3333-4444-555555555555"
OTHER_ID = "99999999-2222-3333-4444-555555555555"
RECORD_ID = "aaaaaaaa-2222-3333-4444-555555555555"
GROCERIES = {"id": LIST_ID, "name": "Groceries", "kind": "spending", "is_default": False, "count": 0}


@pytest.fixture
def calls(app, monkeypatch):
    app.include_router(records.router, prefix="/api")
    monkeypatch.setattr(records, "records_limiter", SlidingWindowRateLimiter(1000, 60))
    seen = []

    async def tracker_lists(user_id):
        seen.append(("lists", user_id))
        return [GROCERIES]

    async def create_tracker_list(user_id, name, kind):
        seen.append(("create", user_id, name, kind))
        if name == "taken":
            raise ChatServiceError(grpc.StatusCode.ALREADY_EXISTS, "x")
        if name == "full":
            raise ChatServiceError(grpc.StatusCode.RESOURCE_EXHAUSTED, "You can keep at most 30 lists.")
        return {**GROCERIES, "name": name, "kind": kind}

    async def rename_tracker_list(user_id, list_id, name):
        seen.append(("rename", user_id, list_id, name))
        if list_id == OTHER_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "x")
        return {**GROCERIES, "name": name}

    async def delete_tracker_list(user_id, list_id):
        seen.append(("delete", user_id, list_id))
        if list_id == OTHER_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "x")
        return True

    async def list_records(user_id, date_from, date_to, category, limit, **more):
        seen.append(("records", user_id, category, limit, more))
        return {"items": [], "total": 0, "matched": 0}

    async def record_totals(user_id, date_from, date_to, category, **more):
        seen.append(("totals", user_id, more))
        return []

    async def save_record(user_id, record_id, amount, unit, category, entry_date, **more):
        seen.append(("save", user_id, record_id, more))
        if more.get("list_id") == OTHER_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "List not found.")  # what the real service says
        return {"id": record_id, "amount": amount, "unit": unit, "category": category, "entry_date": entry_date,
                "list_id": more.get("list_id", "")}

    for name, fn in list(locals().items()):
        if name in ("create_tracker_list", "rename_tracker_list", "delete_tracker_list", "list_records",
                    "record_totals", "save_record"):
            monkeypatch.setattr(chat_client, name, fn, raising=False)

    monkeypatch.setattr(chat_client, "tracker_lists", tracker_lists, raising=False)

    return seen


def test_lists_need_a_login(client, calls):
    assert client.get("/api/records/lists").status_code == 401
    assert client.post("/api/records/lists", json={"name": "x", "kind": "spending"}).status_code == 401
    assert client.patch(f"/api/records/lists/{LIST_ID}", json={"name": "x"}).status_code == 401
    assert client.delete(f"/api/records/lists/{LIST_ID}").status_code == 401
    assert calls == []


def test_listing_the_lists_uses_the_session_user(logged_in, calls, user):
    reply = logged_in.get("/api/records/lists")

    assert reply.status_code == 200 and reply.json() == {"lists": [GROCERIES]}
    assert calls == [("lists", user.id)]


def test_creating_a_list_passes_the_name_and_kind(logged_in, calls, user):
    reply = logged_in.post("/api/records/lists", json={"name": "Gym", "kind": "workout"})

    assert reply.status_code == 201 and reply.json()["name"] == "Gym" and reply.json()["kind"] == "workout"
    assert calls == [("create", user.id, "Gym", "workout")]


@pytest.mark.parametrize("body", [
    {"name": "", "kind": "spending"}, {"name": "x" * 41, "kind": "spending"}, {"name": "Gym", "kind": "other"},
    {"kind": "spending"}, {"name": "Gym"},
])
def test_an_invalid_list_is_refused_before_the_service(logged_in, calls, body):
    assert logged_in.post("/api/records/lists", json=body).status_code == 422
    assert calls == []


def test_a_taken_name_and_a_full_account_are_conflicts(logged_in, calls):
    taken = logged_in.post("/api/records/lists", json={"name": "taken", "kind": "spending"})
    full = logged_in.post("/api/records/lists", json={"name": "full", "kind": "spending"})

    assert taken.status_code == 409 and "already" in taken.json()["detail"].lower()
    assert full.status_code == 409 and "30 lists" in full.json()["detail"]


def test_rename_and_delete_a_list(logged_in, calls, user):
    renamed = logged_in.patch(f"/api/records/lists/{LIST_ID}", json={"name": "Food shop"})
    deleted = logged_in.delete(f"/api/records/lists/{LIST_ID}")

    assert renamed.status_code == 200 and renamed.json()["name"] == "Food shop"
    assert deleted.status_code == 204
    assert calls == [("rename", user.id, LIST_ID, "Food shop"), ("delete", user.id, LIST_ID)]


def test_another_users_list_is_not_found(logged_in, calls):
    assert logged_in.patch(f"/api/records/lists/{OTHER_ID}", json={"name": "x"}).status_code == 404
    assert logged_in.delete(f"/api/records/lists/{OTHER_ID}").status_code == 404


def test_a_list_id_that_is_not_an_id_is_refused(logged_in, calls):
    assert logged_in.delete("/api/records/lists/nonsense").status_code == 422
    assert calls == []


def test_records_can_be_filtered_totalled_and_saved_per_list(logged_in, calls, user):
    logged_in.get(f"/api/records?list_id={LIST_ID}")
    logged_in.get(f"/api/records/totals?from=2026-12-01&to=2026-12-31&list_id={LIST_ID}")
    saved = logged_in.put(f"/api/records/{RECORD_ID}", json={
        "amount": "60", "unit": "inr", "category": "milk", "entry_date": "2026-12-05", "list_id": LIST_ID,
    })

    assert saved.status_code == 200 and saved.json()["list_id"] == LIST_ID
    assert calls == [
        ("records", user.id, "", 50, {"list_id": LIST_ID}),
        ("totals", user.id, {"list_id": LIST_ID}),
        ("save", user.id, RECORD_ID, {"list_id": LIST_ID}),
    ]


def test_without_a_list_the_calls_are_made_as_before(logged_in, calls, user):
    logged_in.get("/api/records")
    logged_in.put(f"/api/records/{RECORD_ID}", json={"amount": "60", "unit": "", "category": "milk", "entry_date": "2026-12-05"})

    assert calls == [("records", user.id, "", 50, {}), ("save", user.id, RECORD_ID, {})]


def test_saving_into_another_users_list_is_not_found(logged_in, calls):
    reply = logged_in.put(f"/api/records/{RECORD_ID}", json={
        "amount": "60", "unit": "", "category": "milk", "entry_date": "2026-12-05", "list_id": OTHER_ID,
    })

    assert reply.status_code == 404 and "list" in reply.json()["detail"].lower()


def test_clearing_a_list_needs_a_login():
    from fastapi.testclient import TestClient

    from main import app

    assert TestClient(app).delete(f"/api/records/lists/{LIST_ID}/records").status_code in (401, 403)


@pytest.mark.parametrize("kind", ["habit", "total", "average", "reading"])
def test_each_extra_list_kind_is_accepted_and_passed_on(logged_in, calls, kind):
    reply = logged_in.post("/api/records/lists", json={"name": "Mine", "kind": kind})

    assert reply.status_code == 201 and reply.json()["kind"] == kind


@pytest.mark.parametrize("kind", ["habit", "total", "average", "reading"])
def test_an_extra_kind_cannot_be_a_checklist(logged_in, calls, kind):
    assert logged_in.post("/api/records/lists", json={"name": "Mine", "kind": kind, "checklist": True}).status_code == 422


def test_a_switched_off_service_gives_a_plain_message(logged_in, calls, monkeypatch):
    async def refuse(user_id, name, kind, **more):
        raise ChatServiceError(grpc.StatusCode.FAILED_PRECONDITION, "x")

    monkeypatch.setattr(chat_client, "create_tracker_list", refuse)

    reply = logged_in.post("/api/records/lists", json={"name": "Water", "kind": "total"})

    assert reply.status_code == 409 and reply.json()["detail"] == "These list types are switched off."
