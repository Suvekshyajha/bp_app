"""The Tracker endpoints check the login and pass on to the chat service."""

import grpc
import pytest

import chat_client
import records
from conftest import ChatServiceError
from rate_limit import SlidingWindowRateLimiter

RECORD_ID = "11111111-2222-3333-4444-555555555555"
OTHER_ID = "99999999-2222-3333-4444-555555555555"
RECORD = {"amount": "450", "unit": "", "category": "lunch", "entry_date": "2026-12-05"}


@pytest.fixture
def calls(app, monkeypatch):
    app.include_router(records.router, prefix="/api")
    monkeypatch.setattr(records, "records_limiter", SlidingWindowRateLimiter(1000, 60))
    seen = []

    async def list_records(user_id, date_from, date_to, category, limit):
        seen.append(("list", user_id, date_from, date_to, category, limit))
        return {"items": [], "total": 0, "matched": 0}

    async def save_record(user_id, record_id, amount, unit, category, entry_date):
        seen.append(("save", user_id, record_id, amount, unit, category, entry_date))
        if record_id == OTHER_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "x")
        if amount == "999":
            raise ChatServiceError(grpc.StatusCode.RESOURCE_EXHAUSTED, "full")
        if amount == "111":
            raise ChatServiceError(grpc.StatusCode.INVALID_ARGUMENT, "x")
        return {"id": record_id, "amount": amount, "unit": unit, "category": category, "entry_date": entry_date}

    async def delete_record(user_id, record_id):
        seen.append(("delete", user_id, record_id))
        return record_id == RECORD_ID

    async def record_totals(user_id, date_from, date_to, category):
        seen.append(("totals", user_id, date_from, date_to, category))
        return [{"category": "lunch", "unit": "", "total": "750.5", "count": 2}]

    async def record_units(user_id):
        seen.append(("units", user_id))
        return ["km"]

    for name, fn in locals().copy().items():
        if name in ("list_records", "save_record", "delete_record", "record_totals", "record_units"):
            monkeypatch.setattr(chat_client, name, fn, raising=False)

    return seen


def test_records_need_a_login(client, calls):
    assert client.get("/api/records").status_code == 401
    assert client.put(f"/api/records/{RECORD_ID}", json=RECORD).status_code == 401
    assert client.delete(f"/api/records/{RECORD_ID}").status_code == 401
    assert client.get("/api/records/totals?from=2026-12-01&to=2026-12-31").status_code == 401
    assert client.get("/api/records/units").status_code == 401
    assert calls == []


def test_listing_passes_the_session_user_and_filters(logged_in, calls, user):
    reply = logged_in.get("/api/records?from=2026-12-01&to=2026-12-31&category=lunch&limit=20")

    assert reply.status_code == 200 and reply.json() == {"items": [], "total": 0, "matched": 0}
    assert calls == [("list", user.id, "2026-12-01", "2026-12-31", "lunch", 20)]


def test_listing_without_filters_asks_for_everything(logged_in, calls, user):
    logged_in.get("/api/records")

    assert calls == [("list", user.id, "", "", "", 50)]


def test_the_session_user_is_used_not_a_body_user(logged_in, calls, user):
    reply = logged_in.put(f"/api/records/{RECORD_ID}", json={**RECORD, "user_id": "someone-else"})

    assert reply.status_code == 200
    assert reply.json() == {"id": RECORD_ID, "amount": "450", "unit": "", "category": "lunch", "entry_date": "2026-12-05"}
    assert calls == [("save", user.id, RECORD_ID, "450", "", "lunch", "2026-12-05")]


@pytest.mark.parametrize("change", [
    {"amount": "-5"}, {"amount": "0abc"}, {"amount": "1.234"}, {"amount": ""}, {"amount": "12345678901"},
    {"amount": 450}, {"unit": "u" * 21}, {"category": ""}, {"category": "c" * 41}, {"entry_date": "yesterday"},
])
def test_a_bad_record_is_refused_before_the_service(logged_in, calls, change):
    assert logged_in.put(f"/api/records/{RECORD_ID}", json={**RECORD, **change}).status_code == 422
    assert calls == []


@pytest.mark.parametrize("path", ["nope", "123", RECORD_ID + "0"])
def test_a_non_uuid_id_is_422(logged_in, calls, path):
    assert logged_in.put(f"/api/records/{path}", json=RECORD).status_code == 422
    assert logged_in.delete(f"/api/records/{path}").status_code == 422
    assert calls == []


def test_the_service_answers_become_the_right_statuses(logged_in, calls):
    assert logged_in.put(f"/api/records/{OTHER_ID}", json=RECORD).status_code == 404
    assert logged_in.put(f"/api/records/{RECORD_ID}", json={**RECORD, "amount": "999"}).status_code == 409
    assert logged_in.put(f"/api/records/{RECORD_ID}", json={**RECORD, "amount": "111"}).status_code == 400


def test_delete_and_delete_of_a_missing_record(logged_in, calls, user):
    assert logged_in.delete(f"/api/records/{RECORD_ID}").status_code == 204
    assert logged_in.delete(f"/api/records/{OTHER_ID}").status_code == 404
    assert calls == [("delete", user.id, RECORD_ID), ("delete", user.id, OTHER_ID)]


def test_totals_come_from_the_service_not_computed_in_the_route(logged_in, calls, user):
    reply = logged_in.get("/api/records/totals?from=2026-12-01&to=2026-12-31&category=lunch")

    assert reply.status_code == 200
    assert reply.json() == {"totals": [{"category": "lunch", "unit": "", "total": "750.5", "count": 2}]}
    assert calls == [("totals", user.id, "2026-12-01", "2026-12-31", "lunch")]


def test_a_reversed_range_is_400(logged_in, calls):
    assert logged_in.get("/api/records/totals?from=2026-12-31&to=2026-12-01").status_code == 400
    assert logged_in.get("/api/records?from=2026-12-31&to=2026-12-01").status_code == 400
    assert calls == []


def test_totals_need_both_dates(logged_in, calls):
    assert logged_in.get("/api/records/totals?from=2026-12-01").status_code == 422
    assert logged_in.get("/api/records/totals").status_code == 422


def test_units_are_listed_for_suggestions(logged_in, calls, user):
    assert logged_in.get("/api/records/units").json() == {"units": ["km"]}
    assert calls == [("units", user.id)]


def test_the_write_limit_returns_429(logged_in, calls, monkeypatch):
    monkeypatch.setattr(records, "records_limiter", SlidingWindowRateLimiter(1, 60))

    assert logged_in.put(f"/api/records/{RECORD_ID}", json=RECORD).status_code == 200

    blocked = logged_in.put(f"/api/records/{RECORD_ID}", json=RECORD)

    assert blocked.status_code == 429 and "Retry-After" in blocked.headers
    assert len(calls) == 1


def test_an_unavailable_service_is_503(logged_in, calls, monkeypatch):
    async def down(user_id):
        raise ChatServiceError(grpc.StatusCode.UNAVAILABLE, "x")

    monkeypatch.setattr(chat_client, "record_units", down, raising=False)

    assert logged_in.get("/api/records/units").status_code == 503


@pytest.mark.parametrize("code, status, text", [
    (grpc.StatusCode.ALREADY_EXISTS, 409, "That habit is already logged for that day."),
    (grpc.StatusCode.FAILED_PRECONDITION, 400, "A habit is logged as done: an amount of 1 and no unit."),
])
def test_a_refusal_with_a_reason_reaches_the_page_as_text(logged_in, calls, monkeypatch, code, status, text):
    async def refuse(*args, **more):
        raise ChatServiceError(code, text)

    monkeypatch.setattr(chat_client, "save_record", refuse)

    reply = logged_in.put(f"/api/records/{RECORD_ID}", json=RECORD)

    assert reply.status_code == status and reply.json()["detail"] == text


def test_spending_types_need_a_login(client, calls):
    assert client.get("/api/records/types?from=2026-12-01&to=2026-12-31").status_code == 401


def test_spending_types_use_the_sessions_user_and_have_their_own_limit(logged_in, calls, user, monkeypatch):
    seen = []

    async def spending_types(user_id, date_from, date_to):
        seen.append((user_id, date_from, date_to))
        return {"taxi": "Transport"}

    monkeypatch.setattr(chat_client, "spending_types", spending_types, raising=False)
    monkeypatch.setattr(records, "spending_types_limiter", SlidingWindowRateLimiter(1, 60))
    url = "/api/records/types?from=2026-12-01&to=2026-12-31"

    assert logged_in.get(url + "&user_id=someone").json() == {"types": {"taxi": "Transport"}}
    assert seen == [(user.id, "2026-12-01", "2026-12-31")]
    assert logged_in.get(url).status_code == 429
    assert logged_in.get("/api/records/types?from=2026-01-01&to=2026-12-31").status_code == 400
    assert logged_in.get("/api/records/types?from=2026-12-31&to=2026-12-01").status_code == 400
