"""Workout details pass through the records route and the approval card."""

import importlib.util
from pathlib import Path

import pytest

import chat_client
import chat_pb2
import records
from rate_limit import SlidingWindowRateLimiter

LIST_ID = "11111111-2222-3333-4444-555555555555"
RECORD_ID = "aaaaaaaa-2222-3333-4444-555555555555"
BASE = {"amount": "0", "unit": "", "category": "bench press", "entry_date": "2026-12-05", "list_id": LIST_ID}

# The real chat_client, under a private name (other tests install a fake)
_spec = importlib.util.spec_from_file_location(
    "chat_client_workout_under_test", Path(__file__).resolve().parent.parent / "chat_client.py",
)
real = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(real)


@pytest.fixture
def calls(app, monkeypatch):
    app.include_router(records.router, prefix="/api")
    monkeypatch.setattr(records, "records_limiter", SlidingWindowRateLimiter(1000, 60))
    seen = []

    async def save_record(user_id, record_id, amount, unit, category, entry_date, **more):
        seen.append(("save", record_id, more))
        return {"id": record_id, "amount": amount, "unit": unit, "category": category, "entry_date": entry_date, **more}

    monkeypatch.setattr(chat_client, "save_record", save_record, raising=False)

    return seen


def test_a_workout_record_passes_its_details_on(logged_in, calls):
    reply = logged_in.put(f"/api/records/{RECORD_ID}", json={**BASE, "sets": 3, "reps": 10, "weight": "40", "weight_unit": "kg", "minutes": 25})

    assert reply.status_code == 200
    assert calls == [("save", RECORD_ID, {
        "list_id": LIST_ID, "sets": 3, "reps": 10, "weight": "40", "weight_unit": "kg", "minutes": 25,
    })]


def test_only_the_details_given_are_passed(logged_in, calls):
    logged_in.put(f"/api/records/{RECORD_ID}", json={**BASE, "sets": 3})

    assert calls == [("save", RECORD_ID, {"list_id": LIST_ID, "sets": 3})]


def test_a_record_without_details_is_saved_as_before(logged_in, calls):
    logged_in.put(f"/api/records/{RECORD_ID}", json={"amount": "60", "unit": "", "category": "milk", "entry_date": "2026-12-05"})

    assert calls == [("save", RECORD_ID, {})]


@pytest.mark.parametrize("more", [
    {"sets": 0}, {"sets": 1000}, {"reps": -1}, {"reps": 10001}, {"minutes": 1441}, {"weight": "abc"},
    {"weight": "1.234"}, {"weight_unit": "x" * 11}, {"sets": "three"},
])
def test_invalid_details_are_refused_before_the_service(logged_in, calls, more):
    assert logged_in.put(f"/api/records/{RECORD_ID}", json={**BASE, **more}).status_code == 422
    assert calls == []


def test_a_record_from_the_service_carries_its_details_to_the_browser():
    item = real._record(chat_pb2.RecordItem(
        id="r1", amount="0", category="bench press", entry_date="2026-12-05", list_id="l1",
        sets=3, reps=10, weight="40", weight_unit="kg", minutes=25,
    ))

    assert (item["sets"], item["reps"], item["weight"], item["weight_unit"], item["minutes"]) == (3, 10, "40", "kg", 25)


def test_the_client_sends_only_the_details_given(monkeypatch):
    sent = []

    async def fake(name, request, **more):
        sent.append(request)
        return chat_pb2.RecordItem(id="r1")

    monkeypatch.setattr(real, "_history_call", fake)

    import asyncio

    asyncio.run(real.save_record("u1", "r1", "0", "", "bench press", "2026-12-05", list_id="l1", sets=3, weight="40", weight_unit="kg"))

    assert (sent[0].sets, sent[0].reps, sent[0].weight, sent[0].weight_unit, sent[0].minutes) == (3, 0, "40", "kg", 0)


def test_a_workout_card_item_keeps_its_details():
    item = real._proposed_item(chat_pb2.ProposedFact(
        index=0, kind="record", op="add", amount="0", category="bench press", date="2026-12-05",
        list_id="l1", list_name="Gym", sets=3, reps=10, weight="40", weight_unit="kg", minutes=0,
        detail_text="3 x 10 at 40 kg",
    ))

    assert (item["sets"], item["reps"], item["weight"], item["weight_unit"], item["minutes"], item["detail_text"]) == (
        3, 10, "40", "kg", 0, "3 x 10 at 40 kg",
    )
