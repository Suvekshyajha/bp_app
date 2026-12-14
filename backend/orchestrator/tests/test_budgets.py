"""Budget cards through the orchestrator: events, history, the approval reply and the two routes."""

import asyncio
import importlib.util
from pathlib import Path

import grpc
import pytest
from google.protobuf.timestamp_pb2 import Timestamp

import budgets
import chat_client  # the fake that most tests install
import chat_pb2
import records
from conftest import ChatServiceError
from rate_limit import SlidingWindowRateLimiter
from test_Websocket import CHAT, receive_until_done

# The real chat_client, under a private name (other tests install a fake)
_spec = importlib.util.spec_from_file_location(
    "chat_client_budgets_under_test", Path(__file__).resolve().parent.parent / "chat_client.py",
)
real = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(real)

LIST_ID = "aaaaaaaa-2222-3333-4444-555555555555"
OTHER_ID = "99999999-2222-3333-4444-555555555555"
RECORD_ID = "bbbbbbbb-2222-3333-4444-555555555555"


def proto_card(**more):
    return chat_pb2.BudgetCard(
        list_id=LIST_ID, list_name="Groceries", checklist=True, budget="5000", unit="INR", spent="60",
        planned="40", remaining="4940", over=False, skipped=1, missing=["Rs"], converted=["USD"],
        items=[chat_pb2.BudgetItem(id=RECORD_ID, name="milk", amount="60", unit="", done=True)],
        as_of=Timestamp(seconds=1_800_000_000), sentence="Groceries: 4,940 INR left of 5,000 INR.", **more,
    )


CARD = {
    "list_id": LIST_ID, "list_name": "Groceries", "checklist": True, "budget": "5000", "unit": "INR",
    "spent": "60", "planned": "40", "remaining": "4940", "over": False, "skipped": 1,
    "missing": ["Rs"], "converted": ["USD"],
    "items": [{"id": RECORD_ID, "name": "milk", "amount": "60", "unit": "", "done": True}],
    "as_of": "2027-01-15T08:00:00+00:00", "sentence": "Groceries: 4,940 INR left of 5,000 INR.",
}


# ---------- The client ----------

def test_a_budget_card_keeps_every_field():
    assert real._budget_card(proto_card()) == CARD


def test_the_chat_stream_passes_budget_cards_on(monkeypatch):
    events = [
        chat_pb2.ChatEvent(done=chat_pb2.Done(answer="ok", user_message_id="u", assistant_message_id="a")),
        chat_pb2.ChatEvent(budget_card=chat_pb2.BudgetShown(assistant_message_id="a", card=proto_card())),
    ]

    class Call:
        def __aiter__(self):
            return self._events()

        async def _events(self):
            for event in events:
                yield event

        def cancel(self):
            pass

    class Stub:
        def Chat(self, request, **kwargs):
            return Call()

    monkeypatch.setattr(real, "_stubs", lambda: (Stub(), None))
    monkeypatch.setattr(real, "_metadata", lambda: ())

    async def collect():
        return [pair async for pair in real.chat("u1", CHAT, "hi")]

    got = asyncio.run(collect())

    assert [kind for kind, _ in got] == ["done", "budget_card"]
    assert got[1][1] == {"assistant_message_id": "a", "card": CARD}


def test_saved_messages_carry_their_cards_and_others_carry_none(monkeypatch):
    messages = [
        chat_pb2.Message(id="m1", role=chat_pb2.ROLE_ASSISTANT, content="ok", cards=[proto_card()]),
        chat_pb2.Message(id="m2", role=chat_pb2.ROLE_USER, content="hi"),
    ]

    class History:
        async def ListMessages(self, request, **kwargs):
            return chat_pb2.ListMessagesResponse(messages=messages)

    monkeypatch.setattr(real, "_stubs", lambda: (None, History()))
    monkeypatch.setattr(real, "_metadata", lambda: ())

    got = asyncio.run(real.list_messages("u1", CHAT, 20, None))

    assert [item["cards"] for item in got["items"]] == [[CARD], []]


def test_the_approval_reply_carries_the_cards(monkeypatch):
    async def fake(method, request, timeout=None):
        return chat_pb2.ResolveFactProposalResponse(recorded=1, cards=[proto_card()])

    monkeypatch.setattr(real, "_history_call", fake)

    result = asyncio.run(real.resolve_fact_proposal("u1", "t1", [{"index": 0, "approve": True}]))

    assert result == {"remembered": [], "journaled": 0, "recorded": 1, "cards": [CARD]}


def test_the_client_sends_the_tick_and_returns_the_card(monkeypatch):
    seen = {}

    async def fake(method, request, timeout=None):
        seen["method"], seen["request"] = method, request
        return chat_pb2.TickBudgetResponse(message_id="m9", text="Ticked off: milk.", card=proto_card())

    monkeypatch.setattr(real, "_history_call", fake)

    result = asyncio.run(real.tick_budget_item("u1", CHAT, RECORD_ID, True, "45", "rs"))

    assert result == {"message_id": "m9", "text": "Ticked off: milk.", "card": CARD}
    sent = seen["request"]
    assert (seen["method"], sent.user_id, sent.conversation_id, sent.record_id, sent.done, sent.amount, sent.unit) == (
        "TickBudgetItem", "u1", CHAT, RECORD_ID, True, "45", "rs",
    )


def test_a_tick_with_nothing_to_show_returns_no_card(monkeypatch):
    async def fake(method, request, timeout=None):
        return chat_pb2.TickBudgetResponse(text="How much was the bread?")

    monkeypatch.setattr(real, "_history_call", fake)

    result = asyncio.run(real.tick_budget_item("u1", CHAT, RECORD_ID, True))

    assert result == {"message_id": "", "text": "How much was the bread?", "card": None}


def test_the_client_asks_for_a_status(monkeypatch):
    seen = {}

    async def fake(method, request, timeout=None):
        seen["request"] = request
        return proto_card()

    monkeypatch.setattr(real, "_history_call", fake)

    assert asyncio.run(real.get_budget_status("u1", LIST_ID)) == CARD
    assert (seen["request"].user_id, seen["request"].list_id) == ("u1", LIST_ID)


# ---------- The WebSocket ----------

def test_a_budget_card_follows_done_and_names_the_chat_and_message(logged_in, fake_service):
    fake_service.budget_cards = [{"assistant_message_id": "a1", "card": CARD}]

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "my groceries budget is 5000", "conversation_id": CHAT})
        received = receive_until_done(ws)
        follow = ws.receive_json()

    assert received[-1]["type"] == "done"
    assert follow == {"type": "budget_card", "conversation_id": CHAT, "assistant_message_id": "a1", "card": CARD}


def test_an_answer_with_no_budget_sends_no_card(logged_in, fake_service):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "hello", "conversation_id": CHAT})
        receive_until_done(ws)
        ws.send_json({"query": "again", "conversation_id": CHAT})
        second = receive_until_done(ws)

    assert all(message.get("type") != "budget_card" for message in second)


# ---------- The routes ----------

@pytest.fixture
def calls(app, monkeypatch):
    app.include_router(budgets.router, prefix="/api")
    monkeypatch.setattr(records, "records_limiter", SlidingWindowRateLimiter(1000, 60))
    seen = []

    async def get_budget_status(user_id, list_id):
        seen.append(("status", user_id, list_id))
        if list_id == OTHER_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "Budget not found.")
        return CARD

    async def tick_budget_item(user_id, conversation_id, record_id, done, amount="", unit=""):
        seen.append(("tick", user_id, conversation_id, record_id, done, amount, unit))
        if record_id == OTHER_ID:
            raise ChatServiceError(grpc.StatusCode.NOT_FOUND, "Item not found.")
        if amount == "7":
            raise ChatServiceError(grpc.StatusCode.INVALID_ARGUMENT, "Invalid amount.")
        return {"message_id": "m9", "text": "Ticked off: milk.", "card": CARD}

    monkeypatch.setattr(chat_client, "get_budget_status", get_budget_status, raising=False)
    monkeypatch.setattr(chat_client, "tick_budget_item", tick_budget_item, raising=False)

    return seen


def test_both_routes_need_a_login(client, calls):
    assert client.get(f"/api/budgets/{LIST_ID}").status_code == 401
    assert client.post(f"/api/budgets/items/{RECORD_ID}", json={"conversation_id": CHAT, "done": True}).status_code == 401
    assert calls == []


def test_the_status_passes_the_session_user_and_returns_the_card(logged_in, calls, user):
    reply = logged_in.get(f"/api/budgets/{LIST_ID}")

    assert reply.status_code == 200 and reply.json() == CARD
    assert calls == [("status", user.id, LIST_ID)]


def test_ticking_passes_the_session_user_and_the_chat_and_returns_the_confirmation(logged_in, calls, user):
    reply = logged_in.post(
        f"/api/budgets/items/{RECORD_ID}",
        json={"conversation_id": CHAT, "done": True, "amount": "45.50", "unit": "rs"},
    )

    assert reply.status_code == 200
    assert reply.json() == {"message_id": "m9", "text": "Ticked off: milk.", "card": CARD}
    assert calls == [("tick", user.id, CHAT, RECORD_ID, True, "45.50", "rs")]


def test_unticking_sends_false_and_no_price(logged_in, calls, user):
    logged_in.post(f"/api/budgets/items/{RECORD_ID}", json={"conversation_id": CHAT, "done": False})

    assert calls == [("tick", user.id, CHAT, RECORD_ID, False, "", "")]


@pytest.mark.parametrize("body", [
    {}, {"done": True}, {"conversation_id": CHAT},
    {"conversation_id": CHAT, "done": "maybe"}, {"conversation_id": CHAT, "done": None},
    {"conversation_id": "x", "done": True},
    {"conversation_id": "bad id with spaces", "done": True},
    {"conversation_id": CHAT, "done": True, "amount": "abc"},
    {"conversation_id": CHAT, "done": True, "amount": "-5"},
    {"conversation_id": CHAT, "done": True, "amount": "1" * 11},
    {"conversation_id": CHAT, "done": True, "amount": "1.234"},
    {"conversation_id": CHAT, "done": True, "unit": "u" * 21},
])
def test_a_bad_tick_is_refused_before_the_service(logged_in, calls, body):
    assert logged_in.post(f"/api/budgets/items/{RECORD_ID}", json=body).status_code == 422
    assert calls == []


def test_ids_that_are_not_ids_are_refused_before_the_service(logged_in, calls):
    assert logged_in.get("/api/budgets/nonsense").status_code == 422
    assert logged_in.post("/api/budgets/items/nonsense", json={"conversation_id": CHAT, "done": True}).status_code == 422
    assert calls == []


def test_another_users_list_or_item_is_not_found(logged_in, calls):
    assert logged_in.get(f"/api/budgets/{OTHER_ID}").status_code == 404
    assert logged_in.post(f"/api/budgets/items/{OTHER_ID}", json={"conversation_id": CHAT, "done": True}).status_code == 404


def test_a_price_the_service_refuses_is_a_400(logged_in, calls):
    reply = logged_in.post(f"/api/budgets/items/{RECORD_ID}", json={"conversation_id": CHAT, "done": True, "amount": "7"})

    assert reply.status_code == 400


def test_an_unavailable_service_is_a_503(logged_in, calls, monkeypatch):
    async def down(*args, **kwargs):
        raise ChatServiceError(grpc.StatusCode.UNAVAILABLE, "down")

    monkeypatch.setattr(chat_client, "get_budget_status", down, raising=False)

    assert logged_in.get(f"/api/budgets/{LIST_ID}").status_code == 503


# ---------- The approval route ----------

def test_the_approval_route_returns_the_cards(logged_in, user, monkeypatch):
    async def resolve(user_id, thread_id, decisions):
        return {"remembered": [], "journaled": 0, "recorded": 1, "cards": [CARD]}

    monkeypatch.setattr(chat_client, "resolve_fact_proposal", resolve, raising=False)
    thread = "11111111-2222-3333-4444-555555555555"

    reply = logged_in.post(f"/api/facts/proposals/{thread}", json={"decisions": [{"index": 0, "approve": True}]})

    assert reply.status_code == 200 and reply.json()["cards"] == [CARD]
