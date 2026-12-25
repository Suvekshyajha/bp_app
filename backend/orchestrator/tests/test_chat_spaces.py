"""Chats by space: the space is checked with records before the chat service hears of it."""

import grpc
import pytest

import records_client
import records_pb2
import spaces
import websocket
from conftest import ChatServiceError
from rate_limit import SlidingWindowRateLimiter

CHAT = "conv-12345678"
MINE = "22222222-2222-4333-8444-555555555555"
THEIRS = "33333333-2222-4333-8444-555555555555"


@pytest.fixture(autouse=True)
def asked(monkeypatch):
    for module, name in ((websocket, "chat_limiter"), (spaces, "spaces_limiter")):
        monkeypatch.setattr(module, name, SlidingWindowRateLimiter(1000, 60))

    calls = []

    async def ask(method, message, user_id):
        calls.append((method, user_id, message.id))

        if message.id != MINE:
            raise records_client.RecordsRefused(grpc.StatusCode.NOT_FOUND, "Space not found.")

        return records_pb2.Space(id=MINE)

    monkeypatch.setattr(records_client, "ask", ask)

    return calls


def say(client, **more):
    """The messages up to the end of the answer, or the error."""

    with client.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "hello", "conversation_id": CHAT, **more})
        got = []

        while not got or (got[-1].get("type") != "done" and "error" not in got[-1]):
            got.append(ws.receive_json())

        return got


def test_a_message_carries_the_users_space(logged_in, user, fake_service, asked):
    assert say(logged_in, space_id=MINE)[-1]["type"] == "done"
    assert fake_service.chat_options[-1]["space_id"] == MINE
    assert asked == [("GetSpace", user.id, MINE)]


@pytest.mark.parametrize("more", [{}, {"space_id": None}, {"space_id": ""}])
def test_without_a_space_nothing_is_asked_or_sent(logged_in, fake_service, asked, more):
    assert say(logged_in, **more)[-1]["type"] == "done"
    assert "space_id" not in fake_service.chat_options[-1]
    assert asked == []


@pytest.mark.parametrize("space", [THEIRS, "nope", 5, ["x"], {"a": 1}, True])
def test_a_space_that_is_not_the_users_stops_the_message(logged_in, fake_service, space):
    assert say(logged_in, space_id=space) == [{"error": "Space not found.", "conversation_id": CHAT}]
    assert fake_service.calls == []


def test_a_refused_space_does_not_use_up_the_apps_daily_limit(logged_in, monkeypatch):
    monkeypatch.setattr(websocket, "global_chat_limiter", SlidingWindowRateLimiter(1, 60))
    say(logged_in, space_id=THEIRS)

    assert say(logged_in)[-1]["type"] == "done"


def test_records_being_away_is_said_and_the_connection_stays(logged_in, fake_service, monkeypatch):
    async def down(*args):
        raise records_client.RecordsDown

    monkeypatch.setattr(records_client, "ask", down)

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "hello", "conversation_id": CHAT, "space_id": MINE})
        assert ws.receive_json()["error"] == "Spaces are unavailable. Please try again."
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}

    assert fake_service.calls == []


def test_the_chat_list_can_hold_one_space(logged_in, user, fake_service):
    assert logged_in.get(f"/api/conversations?space_id={MINE}").status_code == 200
    assert logged_in.get("/api/conversations").status_code == 200
    assert fake_service.calls == [
        ("list_conversations", user.id, 20, None, MINE), ("list_conversations", user.id, 20, None),
    ]

    fake_service.calls.clear()
    assert logged_in.get(f"/api/conversations?space_id={THEIRS}").status_code == 404
    assert fake_service.calls == []


def test_moving_a_chat(logged_in, user, fake_service):
    path = f"/api/conversations/{CHAT}/space"
    into, out = (logged_in.put(path, json={"space_id": space}) for space in (MINE, None))

    assert (into.status_code, into.json()) == (200, {"id": CHAT, "space_id": MINE})
    assert (out.status_code, out.json()) == (200, {"id": CHAT, "space_id": ""})
    assert fake_service.calls == [("move", user.id, CHAT, MINE), ("move", user.id, CHAT, "")]

    fake_service.calls.clear()
    assert logged_in.put(path, json={"space_id": THEIRS}).status_code == 404
    assert logged_in.put(path, json={}).status_code == 422
    assert logged_in.put("/api/conversations/no!/space", json={"space_id": None}).status_code == 404
    assert fake_service.calls == []


@pytest.mark.parametrize("code, status", [(grpc.StatusCode.NOT_FOUND, 404), (grpc.StatusCode.UNAVAILABLE, 503)])
def test_a_move_that_failed_says_so(logged_in, fake_service, code, status):
    fake_service.history_error = ChatServiceError(code)

    assert logged_in.put(f"/api/conversations/{CHAT}/space", json={"space_id": None}).status_code == status


def test_the_routes_need_a_login(client, fake_service):
    assert client.get(f"/api/conversations?space_id={MINE}").status_code == 401
    assert client.put(f"/api/conversations/{CHAT}/space", json={"space_id": MINE}).status_code == 401
    assert fake_service.calls == []
