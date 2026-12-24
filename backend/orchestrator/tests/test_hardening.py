"""Limits on chat connections, account checks, response headers and session age."""

import asyncio
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import auth
import main
import routes
import websocket
from models import UserSession
from rate_limit import SlidingWindowRateLimiter

NEW_USER = {"username": "carol", "email": "carol@example.com"}


@pytest.fixture(autouse=True)
def fresh_limits(monkeypatch):
    monkeypatch.setattr(websocket, "chat_limiter", SlidingWindowRateLimiter(1000, 60))
    monkeypatch.setattr(websocket, "ping_limiter", SlidingWindowRateLimiter(1000, 60), raising=False)
    for name in ("signup_ip_limiter", "login_ip_limiter",
                 "login_failure_limiter", "login_account_limiter"):
        monkeypatch.setattr(routes, name, SlidingWindowRateLimiter(1000, 60))


@pytest.fixture
def full_client(app):
    """The real application (all middleware), on the test database."""
    main.app.dependency_overrides.update(app.dependency_overrides)
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def ping(ws):
    ws.send_json({"type": "ping"})
    return ws.receive_json()


# ---------- WebSocket limits ----------

def test_one_user_may_hold_only_so_many_connections(logged_in, monkeypatch):
    monkeypatch.setattr(websocket, "MAX_SOCKETS_PER_USER", 2)

    with logged_in.websocket_connect("/ws/chat") as first:
        assert ping(first) == {"type": "pong"}

        with logged_in.websocket_connect("/ws/chat") as second:
            assert ping(second) == {"type": "pong"}

            with logged_in.websocket_connect("/ws/chat") as third:
                with pytest.raises(WebSocketDisconnect) as closed:
                    third.receive_json()

            assert closed.value.code == websocket.WS_TOO_MANY

        # A closed connection frees its place
        with logged_in.websocket_connect("/ws/chat") as again:
            assert ping(again) == {"type": "pong"}


def test_a_flood_of_pings_closes_the_connection(logged_in, monkeypatch):
    monkeypatch.setattr(websocket, "ping_limiter", SlidingWindowRateLimiter(3, 60))

    with logged_in.websocket_connect("/ws/chat") as ws:
        for _ in range(3):
            assert ping(ws) == {"type": "pong"}

        with pytest.raises(WebSocketDisconnect) as closed:
            ping(ws)

    assert closed.value.code == websocket.WS_TOO_MANY


def test_the_answers_in_progress_limit_covers_all_connections(logged_in, monkeypatch):
    async def never_finishes(*args, **kwargs):
        yield "context", []
        yield "token", "a"
        await asyncio.sleep(3600)

    monkeypatch.setattr(websocket.chat_client, "chat", never_finishes)

    with logged_in.websocket_connect("/ws/chat") as first:
        for number in range(3):
            first.send_json({"query": "q", "conversation_id": f"conv-0000000{number}"})
            assert first.receive_json()["type"] == "token"

        with logged_in.websocket_connect("/ws/chat") as second:
            second.send_json({"query": "q", "conversation_id": "conv-99999999"})

            assert "Too many chats" in second.receive_json()["error"]


def test_session_checks_do_not_run_on_the_event_loop(logged_in, monkeypatch):
    on_loop = []

    def watched(real):
        def call(*args):
            try:
                asyncio.get_running_loop()
                on_loop.append(real.__name__)
            except RuntimeError:
                pass
            return real(*args)
        return call

    monkeypatch.setattr(websocket, "get_session_user_id", watched(auth.get_session_user_id))
    monkeypatch.setattr(websocket, "extend_session", watched(auth.extend_session))

    with logged_in.websocket_connect("/ws/chat") as ws:
        ping(ws)
        ws.send_json({"query": "hello", "conversation_id": "conv-12345678"})
        while ws.receive_json().get("type") != "done":
            pass

    assert on_loop == []


# ---------- accounts ----------

@pytest.mark.parametrize("password", ["12345678", "password123", "Password1", "aaaaaaaaaa", "87654321"])
def test_a_common_password_is_refused_at_signup(full_client, password):
    reply = full_client.post("/api/signup", json={**NEW_USER, "password": password},
                             headers={"origin": "http://localhost:5173"})

    assert reply.status_code == 400
    assert "too common" in reply.json()["detail"]


def test_an_ordinary_password_is_accepted(full_client):
    reply = full_client.post("/api/signup", json={**NEW_USER, "password": "violet-harbour-42"},
                             headers={"origin": "http://localhost:5173"})

    assert reply.status_code == 200


CODE = "maple-lantern-42"
NO_CODE = "An invite code is needed to sign up."


def sign_up(client, email="carol@example.com", **more):
    return client.post("/api/signup", headers={"origin": "http://localhost:5173"},
                       json={"username": "carol", "email": email, "password": "violet-harbour-42", **more})


@pytest.mark.parametrize("sent", [{}, {"invite_code": ""}, {"invite_code": "wrong"}, {"invite_code": "caf\u00e9"}])
def test_signup_without_the_invite_code_is_refused(full_client, monkeypatch, sent):
    monkeypatch.setenv("SIGNUP_CODE", CODE)

    reply = sign_up(full_client, **sent)

    assert reply.status_code == 403
    assert reply.json()["detail"] == NO_CODE


def test_the_right_invite_code_lets_you_in(full_client, monkeypatch):
    monkeypatch.setenv("SIGNUP_CODE", CODE)

    assert sign_up(full_client, invite_code=f" {CODE} ").status_code == 200


def test_without_the_code_nobody_learns_who_has_an_account(full_client, monkeypatch):
    assert sign_up(full_client).status_code == 200  # open while no code is set
    monkeypatch.setenv("SIGNUP_CODE", CODE)

    taken, free = sign_up(full_client), sign_up(full_client, "nobody@example.com")

    assert (taken.status_code, taken.json()) == (free.status_code, free.json())


@pytest.mark.parametrize("code, required", [("", False), ("  ", False), (CODE, True)])
def test_the_form_can_ask_whether_a_code_is_needed(full_client, monkeypatch, code, required):
    monkeypatch.setenv("SIGNUP_CODE", code)

    reply = full_client.get("/api/signup-options")

    assert reply.json() == {"invite_required": required}


def test_a_login_for_an_unknown_email_still_checks_a_password(client, app, monkeypatch):
    app.include_router(routes.router, prefix="/api")
    checked = []

    def verify(password, hashed):
        checked.append(hashed)
        return False

    monkeypatch.setattr(routes, "verify_password", verify)

    reply = client.post("/api/login", json={"email": "nobody@example.com", "password": "x"})

    assert reply.status_code == 401
    assert checked == [auth.DUMMY_PASSWORD_HASH]


# ---------- the HTTP surface ----------

@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_api_description_is_not_public(full_client, path):
    assert full_client.get(path).status_code == 404


def test_every_api_reply_carries_the_security_headers(full_client):
    headers = full_client.get("/api/health").headers

    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in headers["content-security-policy"]


def test_hsts_is_sent_only_where_cookies_require_https(full_client, monkeypatch):
    monkeypatch.setattr(auth, "COOKIE_SECURE", False)
    assert "strict-transport-security" not in full_client.get("/api/health").headers

    monkeypatch.setattr(auth, "COOKIE_SECURE", True)
    assert "max-age=" in full_client.get("/api/health").headers["strict-transport-security"]


# ---------- session age ----------

def test_a_session_ends_after_its_longest_life_even_when_active(db, user):
    token = auth.create_session(db, user.id)
    db.query(UserSession).update({
        "created_at": auth._now() - timedelta(hours=auth.SESSION_MAX_HOURS, minutes=1),
        "expires_at": auth._now() + timedelta(minutes=10),
    })
    db.commit()

    assert auth.get_session_user_id(db, token) is None


def test_a_younger_session_stays(db, user):
    token = auth.create_session(db, user.id)
    db.query(UserSession).update({"created_at": auth._now() - timedelta(hours=1)})
    db.commit()

    assert auth.get_session_user_id(db, token) == user.id
