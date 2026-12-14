"""Number records on the approval card: the fields pass through the orchestrator."""

import asyncio
import importlib.util
from pathlib import Path

import pytest

import chat_client  # the fake that most tests install: used to stand in for the service
import chat_pb2
from test_facts_routes import FACT_ID, calls  # noqa: F401

# The real chat_client, under a private name (other tests install a fake)
_spec = importlib.util.spec_from_file_location(
    "chat_client_records_under_test", Path(__file__).resolve().parent.parent / "chat_client.py",
)
real = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(real)


def test_a_record_card_item_keeps_its_fields():
    item = real._proposed_item(chat_pb2.ProposedFact(
        index=0, kind="record", op="add", amount="450", unit="", category="lunch",
        date="2026-12-10", date_assumed=True, previous="", list_id="list-1", list_name="Groceries",
    ))

    assert item == {
        "index": 0, "kind": "record", "op": "add", "text": "", "previous": "",
        "amount": "450", "unit": "", "category": "lunch", "date": "2026-12-10", "date_assumed": True,
        "list_id": "list-1", "list_name": "Groceries",
        "sets": 0, "reps": 0, "weight": "", "weight_unit": "", "minutes": 0, "detail_text": "",
    }


def test_a_fact_and_a_journal_item_do_not_gain_record_fields():
    fact = real._proposed_item(chat_pb2.ProposedFact(index=0, op="add", text="Likes tea"))
    journal = real._proposed_item(chat_pb2.ProposedFact(index=1, kind="journal", op="add", text="x", title="t", date="2026-12-03"))

    assert "amount" not in fact and "amount" not in journal


def test_the_client_sends_the_record_fields_and_returns_how_many_were_recorded(monkeypatch):
    seen = {}

    async def fake(method, request, timeout=None):
        seen["method"], seen["request"] = method, request
        return chat_pb2.ResolveFactProposalResponse(remembered=["x"], journaled=1, recorded=2)

    monkeypatch.setattr(real, "_history_call", fake)

    result = asyncio.run(real.resolve_fact_proposal("u1", "t1", [
        {"index": 0, "approve": True, "amount": "500", "unit": "inr", "category": "dinner", "date": "2026-12-05"},
        {"index": 1, "approve": False},
    ]))

    assert result == {"remembered": ["x"], "journaled": 1, "recorded": 2, "cards": []}
    first, second = seen["request"].decisions
    assert (first.amount, first.unit, first.category, first.date) == ("500", "inr", "dinner", "2026-12-05")
    assert (second.amount, second.unit, second.category) == ("", "", "")


def test_the_route_passes_record_fields_on_and_returns_recorded(logged_in, user, monkeypatch):
    seen = []

    async def resolve(user_id, thread_id, decisions):
        seen.append((user_id, thread_id, decisions))
        return {"remembered": [], "journaled": 0, "recorded": 1}

    monkeypatch.setattr(chat_client, "resolve_fact_proposal", resolve, raising=False)
    body = {"decisions": [{"index": 0, "approve": True, "amount": "500.5", "unit": "inr", "category": "dinner", "list_id": None, "date": "2026-12-05"}]}

    response = logged_in.post(f"/api/facts/proposals/{FACT_ID}", json=body)

    assert response.status_code == 200 and response.json() == {"remembered": [], "journaled": 0, "recorded": 1}
    assert seen == [(user.id, FACT_ID, [{
        "index": 0, "approve": True, "text": None, "title": None, "date": "2026-12-05",
        "amount": "500.5", "unit": "inr", "category": "dinner", "list_id": None,
    }])]


@pytest.mark.parametrize("change", [{"amount": "1" * 21}, {"unit": "u" * 21}, {"category": "c" * 41}])
def test_too_long_record_fields_are_refused_before_the_service(logged_in, calls, change):  # noqa: F811
    body = {"decisions": [{"index": 0, "approve": True, **change}]}

    assert logged_in.post(f"/api/facts/proposals/{FACT_ID}", json=body).status_code == 422
    assert calls == []
