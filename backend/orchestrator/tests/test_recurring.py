"""Recurring expense routes, and what the timer tells whom."""

import asyncio
from types import SimpleNamespace

import grpc
import pytest

import records_client
import records_pb2 as pb
import recurring
import timed_work
import websocket
from rate_limit import SlidingWindowRateLimiter

ID, LIST = "11111111-2222-4333-8444-555555555555", "99999999-2222-4333-8444-555555555555"
BODY = {"list_id": LIST, "amount": "8000", "unit": "Rs", "category": "rent", "repeat": "monthly", "start": "2027-01-01", "zone": "Asia/Kathmandu"}


@pytest.fixture
def calls(app, monkeypatch):
    app.include_router(recurring.router, prefix="/api")
    monkeypatch.setattr(recurring, "recurring_limiter", SlidingWindowRateLimiter(1000, 60))
    box = SimpleNamespace(seen=[], fail={}, told=[], due=[], deleted=True)

    async def ask(method, message, user_id):
        box.seen.append((method, user_id, message))
        if method in box.fail:
            raise box.fail[method]
        rule = pb.Recurring(id=ID, list_id=LIST, amount="8000", category="rent", repeat="monthly", start="2027-01-01", next="2027-01-01")
        return {
            "SaveRecurring": rule, "ListRecurring": pb.RecurringResponse(rules=[rule]),
            "DeleteRecurring": pb.DeletedResponse(deleted=box.deleted), "AddDueRecurring": pb.ChangedUsersResponse(user_ids=box.due),
        }[method]

    monkeypatch.setattr(records_client, "ask", ask)
    monkeypatch.setattr(websocket, "tell_user", lambda user_id, payload: box.told.append((user_id, payload)))
    return box


def test_every_route_uses_the_sessions_user(calls, logged_in, user):
    calls.due = [user.id, "other"]
    listed = logged_in.get("/api/recurring").json()["rules"]
    assert (listed[0]["next"], listed[0]["end"]) == ("2027-01-01", None) and "user_id" not in listed[0]
    assert logged_in.put(f"/api/recurring/{ID}", json={**BODY, "user_id": "someone-else"}).status_code == 200
    assert logged_in.delete(f"/api/recurring/{ID}").status_code == 204

    assert [(name, who) for name, who, _ in calls.seen] == [
        ("ListRecurring", user.id), ("SaveRecurring", user.id), ("AddDueRecurring", ""), ("DeleteRecurring", user.id),
    ]
    # What was due for others is told to them, and never holds what it was
    assert calls.told == [(user.id, {"type": "tracker_changed"}), ("other", {"type": "tracker_changed"})]


def test_a_saved_rule_is_saved_even_when_the_first_record_has_to_wait(calls, logged_in):
    calls.fail["AddDueRecurring"] = records_client.RecordsDown()

    assert logged_in.put(f"/api/recurring/{ID}", json=BODY).status_code == 200


@pytest.mark.parametrize("change", [
    {"repeat": "none"}, {"amount": ""}, {"category": "  "}, {"start": "soon"}, {"list_id": "x"}, {"category": "x" * 41},
])
def test_what_is_not_valid_never_reaches_records(calls, logged_in, change):
    assert logged_in.put(f"/api/recurring/{ID}", json={**BODY, **change}).status_code == 422
    assert calls.seen == []


@pytest.mark.parametrize("error, status", [
    (records_client.RecordsRefused(grpc.StatusCode.NOT_FOUND), 404),
    (records_client.RecordsRefused(grpc.StatusCode.FAILED_PRECONDITION, "There is no day left before the end date."), 422),
    (records_client.RecordsRefused(grpc.StatusCode.RESOURCE_EXHAUSTED, "You can have at most 50."), 409),
    (records_client.RecordsDown(), 503),
])
def test_why_it_was_refused(calls, logged_in, error, status):
    calls.fail["SaveRecurring"] = error

    assert logged_in.put(f"/api/recurring/{ID}", json=BODY).status_code == status
    assert [name for name, *_ in calls.seen] == ["SaveRecurring"]


def test_nobody_without_a_session(calls, client):
    assert client.get("/api/recurring").status_code == 401 and client.put(f"/api/recurring/{ID}", json=BODY).status_code == 401
    calls.deleted = False
    assert calls.seen == []


def test_one_job_that_fails_does_not_stop_the_other(calls, monkeypatch):
    async def broken():
        raise RuntimeError

    monkeypatch.setitem(timed_work.JOBS, "reminders", broken)
    asyncio.run(timed_work.step())

    assert [name for name, *_ in calls.seen] == ["AddDueRecurring"]
