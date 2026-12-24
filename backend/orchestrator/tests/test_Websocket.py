from datetime import datetime, timedelta, timezone

import grpc
import pytest
from starlette.websockets import WebSocketDisconnect

import auth
import websocket
from conftest import ChatServiceError, login, make_user
from models import PasswordReset, UserSession
from rate_limit import SlidingWindowRateLimiter

CHAT = "conv-12345678"


def receive_until_done(ws):
    """Collect messages until the 'done' message of an answer."""
    received = []
    while True:
        message = ws.receive_json()
        received.append(message)
        if message.get("type") == "done" or "error" in message:
            return received


@pytest.fixture(autouse=True)
def generous_limiter(monkeypatch):
    """Default: a limit so high it never gets in the way."""
    monkeypatch.setattr(
        websocket, "chat_limiter", SlidingWindowRateLimiter(1000, 60)
    )


def naive_utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------- connection checks ----------

def test_no_session_cookie_is_closed_with_4401(client):
    with client.websocket_connect("/ws/chat") as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()

    assert closed.value.code == websocket.WS_AUTH_FAILED


def test_origin_that_is_not_allowed_is_closed_with_4403(logged_in):
    with logged_in.websocket_connect(
        "/ws/chat", headers={"origin": "http://evil.example"}
    ) as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()

    assert closed.value.code == websocket.WS_ORIGIN_BLOCKED


# ---------- heartbeat ----------

def test_ping_is_answered_with_pong(logged_in):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"type": "ping"})

        assert ws.receive_json() == {"type": "pong"}


def test_many_pings_do_not_use_up_the_chat_rate_limit(logged_in, monkeypatch):
    monkeypatch.setattr(websocket, "chat_limiter", SlidingWindowRateLimiter(1, 60))

    with logged_in.websocket_connect("/ws/chat") as ws:
        for _ in range(5):
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}

        # The single allowed chat message still goes through
        ws.send_json({"query": "hello", "conversation_id": CHAT})
        assert receive_until_done(ws)[-1]["type"] == "done"


def test_ping_does_not_extend_the_session_but_a_message_does(
    logged_in, db, user
):
    soon = naive_utc_now() + timedelta(minutes=1)
    db.query(UserSession).filter(UserSession.user_id == user.id).update(
        {"expires_at": soon}
    )
    db.commit()

    def expires_at():
        db.expire_all()
        return db.query(UserSession).filter(UserSession.user_id == user.id).one().expires_at

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"type": "ping"})
        ws.receive_json()
        assert expires_at() == soon  # a ping is not "activity"

        ws.send_json({"query": "hello", "conversation_id": CHAT})
        receive_until_done(ws)
        assert expires_at() > soon + timedelta(minutes=5)  # a real message is


def test_ping_on_an_expired_session_closes_with_4401(logged_in, db, user):
    with logged_in.websocket_connect("/ws/chat") as ws:
        db.query(UserSession).filter(UserSession.user_id == user.id).update(
            {"expires_at": naive_utc_now() - timedelta(minutes=1)}
        )
        db.commit()

        ws.send_json({"type": "ping"})

        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()

    assert closed.value.code == websocket.WS_AUTH_FAILED


def test_logging_out_ends_an_open_socket_on_the_next_ping(logged_in, db, user):
    with logged_in.websocket_connect("/ws/chat") as ws:
        db.query(UserSession).filter(UserSession.user_id == user.id).delete()
        db.commit()

        ws.send_json({"type": "ping"})

        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()

    assert closed.value.code == websocket.WS_AUTH_FAILED


# ---------- rate limit ----------

def test_message_over_the_limit_gets_an_error_with_retry_after(logged_in, monkeypatch):
    monkeypatch.setattr(websocket, "chat_limiter", SlidingWindowRateLimiter(1, 60))

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "first", "conversation_id": CHAT})
        assert receive_until_done(ws)[-1]["type"] == "done"

        ws.send_json({"query": "second", "conversation_id": CHAT})
        error = ws.receive_json()

    assert "too quickly" in error["error"]
    assert error["conversation_id"] == CHAT      # frontend matches replies by this
    assert isinstance(error["retry_after"], int)  # frontend builds RateLimitError from this
    assert 1 <= error["retry_after"] <= 60


def test_rate_limited_message_never_reaches_the_chat_service(
    logged_in, fake_service, monkeypatch
):
    monkeypatch.setattr(websocket, "chat_limiter", SlidingWindowRateLimiter(1, 60))

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "first", "conversation_id": CHAT})
        receive_until_done(ws)
        ws.send_json({"query": "blocked", "conversation_id": CHAT})
        ws.receive_json()

    assert [call[2] for call in fake_service.calls] == ["first"]


def test_the_limit_is_per_user(client, db, user, monkeypatch):
    from conftest import make_user

    monkeypatch.setattr(websocket, "chat_limiter", SlidingWindowRateLimiter(1, 60))

    login(client, db, user)
    with client.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "alice", "conversation_id": CHAT})
        receive_until_done(ws)

    bob = make_user(db, "bob")
    login(client, db, bob)  # the cookie now belongs to bob
    with client.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "bob", "conversation_id": "conv-87654321"})
        assert receive_until_done(ws)[-1]["type"] == "done"


# ---------- chat flow and validation ----------

def test_answer_streams_tokens_then_done(logged_in, user, fake_service):
    fake_service.results = [{"id": "m1", "score": 0.9, "payload": {"role": "user", "content": "earlier"}}]

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "  hello  ", "conversation_id": CHAT})
        received = receive_until_done(ws)

    tokens = [m["content"] for m in received if m.get("type") == "token"]
    done = received[-1]

    assert tokens == ["Hel", "lo"]
    assert done["answer"] == "Hello"
    assert done["query"] == "hello"            # trimmed
    assert done["conversation_id"] == CHAT
    assert done["cancelled"] is False
    assert done["results"] == fake_service.results   # the sources reach the browser

    # The chat service got the verified user id and the trimmed question
    assert fake_service.calls == [(user.id, CHAT, "hello")]


@pytest.mark.parametrize("code, message", [
    (grpc.StatusCode.NOT_FOUND, "Conversation not found."),
    (grpc.StatusCode.RESOURCE_EXHAUSTED, "busy"),
    (grpc.StatusCode.DEADLINE_EXCEEDED, "too long"),
    (grpc.StatusCode.UNAVAILABLE, "unavailable"),
    (grpc.StatusCode.INTERNAL, "Something went wrong."),
])
def test_chat_service_errors_become_friendly_messages(
    logged_in, fake_service, code, message
):
    from conftest import ChatServiceError

    fake_service.error = ChatServiceError(code, "details from the service")

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "hi", "conversation_id": CHAT})
        reply = ws.receive_json()

    assert message in reply["error"]
    assert reply["conversation_id"] == CHAT
    assert "details from the service" not in reply["error"]  # never leak internals


def test_invalid_json_gets_an_error_and_the_socket_stays_open(logged_in):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_text("this is not json")
        assert ws.receive_json() == {"error": "Invalid JSON."}

        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


@pytest.mark.parametrize("payload", [
    {"query": ""},
    {"query": "   "},
    {"query": 123},
    {},
])
def test_empty_or_non_string_query_is_rejected(logged_in, payload):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({**payload, "conversation_id": CHAT})
        reply = ws.receive_json()

    assert reply["error"] == "A valid query is required."
    assert reply["conversation_id"] == CHAT


def test_invalid_conversation_id_is_rejected(logged_in):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "hi", "conversation_id": "../../etc"})

        assert ws.receive_json() == {"error": "Invalid conversation id."}


def test_chat_service_saying_not_found_is_reported_to_the_browser(logged_in, fake_service):
    """The service answers NOT_FOUND for a chat that belongs to someone else.
    (The ownership rule itself is tested in the chat service.)"""
    from conftest import ChatServiceError

    fake_service.error = ChatServiceError(grpc.StatusCode.NOT_FOUND, "nope")

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "intruder", "conversation_id": CHAT})
        reply = ws.receive_json()

    assert reply["error"] == "Conversation not found."


# ---------- documents (step 6) ----------

DOC1 = "11111111-1111-4111-8111-111111111111"
DOC2 = "22222222-2222-4222-8222-222222222222"


def ask_with(ws, document_ids):
    message = {"query": "what was revenue", "conversation_id": CHAT}
    if document_ids is not _MISSING:
        message["document_ids"] = document_ids
    ws.send_json(message)
    return receive_until_done(ws)


_MISSING = object()


def test_document_ids_are_cleaned_and_passed_to_the_chat_service(logged_in, fake_service):
    with logged_in.websocket_connect("/ws/chat") as ws:
        received = ask_with(ws, [DOC1.upper(), DOC2, DOC1])

    assert received[-1]["type"] == "done"
    assert fake_service.chat_options[0]["document_ids"] == [DOC1, DOC2]  # canonical, no duplicates


def test_no_document_ids_means_none_are_sent(logged_in, fake_service):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ask_with(ws, _MISSING)
        ask_with(ws, [])

    assert [o["document_ids"] for o in fake_service.chat_options] == [[], []]


def test_five_documents_are_allowed(logged_in, fake_service):
    ids = [f"{i}1111111-1111-4111-8111-111111111111" for i in range(5)]

    with logged_in.websocket_connect("/ws/chat") as ws:
        assert ask_with(ws, ids)[-1]["type"] == "done"

    assert fake_service.chat_options[0]["document_ids"] == ids


def test_duplicates_do_not_count_toward_the_limit(logged_in, fake_service):
    ids = [f"{i}1111111-1111-4111-8111-111111111111" for i in range(5)]

    with logged_in.websocket_connect("/ws/chat") as ws:
        assert ask_with(ws, ids + ids[:1])[-1]["type"] == "done"


@pytest.mark.parametrize("bad", [
    "not-a-list",
    {"id": DOC1},
    [123],
    [None],
    ["nope"],
    [DOC1, "nope"],
    [f"{i}1111111-1111-4111-8111-111111111111" for i in range(6)],  # six different ones
    [DOC1] * 51,
])
def test_invalid_document_ids_are_rejected_and_never_reach_the_chat_service(logged_in, fake_service, bad):
    with logged_in.websocket_connect("/ws/chat") as ws:
        received = ask_with(ws, bad)

    assert received == [{"error": "Invalid document id.", "conversation_id": CHAT}]
    assert fake_service.calls == []


def test_the_socket_stays_usable_after_an_invalid_document_id(logged_in, fake_service):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ask_with(ws, ["nope"])
        assert ask_with(ws, [DOC1])[-1]["type"] == "done"


def test_a_document_still_processing_gets_its_own_message(logged_in, fake_service):
    fake_service.error = ChatServiceError(
        grpc.StatusCode.FAILED_PRECONDITION, "Document is still being processed."
    )

    with logged_in.websocket_connect("/ws/chat") as ws:
        received = ask_with(ws, [DOC1])

    assert received[-1]["error"] == "A selected document is still being processed. Try again in a moment."
    assert received[-1]["conversation_id"] == CHAT


def test_a_missing_document_is_not_reported_as_a_missing_chat(logged_in, fake_service):
    fake_service.error = ChatServiceError(grpc.StatusCode.NOT_FOUND, "Document not found.")

    with logged_in.websocket_connect("/ws/chat") as ws:
        received = ask_with(ws, [DOC1])

    assert received[-1]["error"] == "A selected document was not found."


def test_a_missing_chat_still_says_conversation_not_found(logged_in, fake_service):
    fake_service.error = ChatServiceError(grpc.StatusCode.NOT_FOUND, "Conversation not found.")

    with logged_in.websocket_connect("/ws/chat") as ws:
        received = ask_with(ws, [DOC1])

    assert received[-1]["error"] == "Conversation not found."


def test_facts_proposal_follows_done_and_frees_the_chat(logged_in, fake_service):
    proposal = {"thread_id": "t1", "items": [{"index": 0, "op": "add", "text": "Is vegetarian"}]}
    fake_service.proposal = proposal

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "I am vegetarian", "conversation_id": CHAT})
        received = receive_until_done(ws)
        follow = ws.receive_json()

        # The chat is free again: a second question is accepted
        ws.send_json({"query": "next", "conversation_id": CHAT})
        second = receive_until_done(ws)

    assert received[-1]["type"] == "done" and received[-1]["answer"] == "Hello"
    assert follow == {"type": "facts_proposed", "conversation_id": CHAT, "proposal": proposal}
    assert second[-1]["type"] == "done"


@pytest.mark.parametrize("mode, passed", [
    (None, None), ("off", None), ("auto", "auto"), ("always", "always"),
])
def test_the_web_setting_is_passed_only_when_on(logged_in, fake_service, mode, passed):
    message = {"query": "news", "conversation_id": CHAT}

    if mode:
        message["web_mode"] = mode

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json(message)
        assert receive_until_done(ws)[-1]["type"] == "done"

    assert fake_service.chat_options[0].get("web_mode") == passed


@pytest.mark.parametrize("bad", ["yes", 1, ["auto"], {"a": 1}])
def test_an_unknown_web_setting_is_rejected(logged_in, fake_service, bad):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "news", "conversation_id": CHAT, "web_mode": bad})
        assert "web search" in ws.receive_json()["error"]


# ---------- the same account rules and limits as the REST routes ----------

def closed_code(ws):
    """The next thing the server does must be closing (one read, so a failure cannot hang)."""

    with pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_json()

    return closed.value.code


def test_a_forced_password_change_closes_the_chat(logged_in, db, user, fake_service):
    db.add(PasswordReset(user_id=user.id))
    db.commit()

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"query": "hello", "conversation_id": CHAT})
        assert closed_code(ws) == websocket.WS_AUTH_FAILED

    assert fake_service.calls == []


def test_a_reset_during_an_open_chat_closes_it(logged_in, db, user, fake_service):
    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}

        db.add(PasswordReset(user_id=user.id))
        db.commit()
        ws.send_json({"query": "hello", "conversation_id": CHAT})

        assert closed_code(ws) == websocket.WS_AUTH_FAILED

    assert fake_service.calls == []


@pytest.mark.parametrize("send", [
    lambda ws: ws.send_text("{bad"),
    lambda ws: ws.send_json(["not", "an", "object"]),
    lambda ws: ws.send_json({"type": "cancel", "conversation_id": "!"}),
])
def test_invalid_messages_are_limited(logged_in, monkeypatch, send):
    monkeypatch.setattr(websocket, "ws_frame_limiter", SlidingWindowRateLimiter(5, 60))

    with logged_in.websocket_connect("/ws/chat") as ws:
        for _ in range(5):
            send(ws)
            assert "error" in ws.receive_json()

        send(ws)
        assert closed_code(ws) == websocket.WS_TOO_MANY


# ---------- the daily limit of everyone together ----------

def ask(ws):
    ws.send_json({"query": "hello", "conversation_id": CHAT})
    return receive_until_done(ws)[-1]


def test_everyone_together_has_a_daily_limit(client, db, user, fake_service, monkeypatch):
    monkeypatch.setattr(websocket, "global_chat_limiter", SlidingWindowRateLimiter(1, 86400))
    other = make_user(db, "zoe")

    login(client, db, user)
    with client.websocket_connect("/ws/chat") as ws:
        assert ask(ws)["type"] == "done"

    login(client, db, other)
    with client.websocket_connect("/ws/chat") as ws:
        refused = ask(ws)

    assert refused["error"] == "The app has reached today's message limit. Please try again tomorrow."
    assert refused["conversation_id"] == CHAT and refused["retry_after"] > 0
    assert len(fake_service.calls) == 1


def test_a_message_over_your_own_limit_does_not_use_the_shared_one(logged_in, monkeypatch):
    shared = SlidingWindowRateLimiter(10, 86400)
    monkeypatch.setattr(websocket, "global_chat_limiter", shared)
    monkeypatch.setattr(websocket, "chat_daily_limiter", SlidingWindowRateLimiter(1, 86400))

    with logged_in.websocket_connect("/ws/chat") as ws:
        assert ask(ws)["type"] == "done"
        assert "error" in ask(ws)

    assert shared.count("all") == 1


@pytest.mark.parametrize("payload", [
    {"query": "", "conversation_id": CHAT},
    {"query": "hello", "conversation_id": CHAT, "user_message_id": "nope"},
    {"query": "hello", "conversation_id": CHAT, "document_ids": ["nope"]},
    {"query": "hello", "conversation_id": CHAT, "web_mode": "nope"},
])
def test_a_message_that_is_never_answered_does_not_use_the_shared_limit(logged_in, monkeypatch, payload):
    shared = SlidingWindowRateLimiter(10, 86400)
    monkeypatch.setattr(websocket, "global_chat_limiter", shared)

    with logged_in.websocket_connect("/ws/chat") as ws:
        ws.send_json(payload)
        assert "error" in ws.receive_json()

    assert shared.count("all") == 0


@pytest.mark.parametrize("send", [
    lambda ws: ws.send_bytes(b"\x00\x01"),
    lambda ws: ws.send_text("[" * 60000),
], ids=["binary", "deeply nested"])
def test_unreadable_messages_are_answered_and_limited(logged_in, monkeypatch, send):
    monkeypatch.setattr(websocket, "ws_frame_limiter", SlidingWindowRateLimiter(2, 60))

    with logged_in.websocket_connect("/ws/chat") as ws:
        for _ in range(2):
            send(ws)
            assert ws.receive_json() == {"error": "Invalid JSON."}

        send(ws)
        assert closed_code(ws) == websocket.WS_TOO_MANY
