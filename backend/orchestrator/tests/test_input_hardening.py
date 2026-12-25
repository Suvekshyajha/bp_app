"""Odd input at the door: ids, headers, addresses, and connections without a login."""

import logging

import pytest
from starlette.websockets import WebSocketDisconnect

import main
import websocket
from rate_limit import SlidingWindowRateLimiter, client_ip

ORIGIN = {"origin": "http://localhost:5173"}
CHAT = "3f2a9c01-b7de-4a11-9c55-aa01b7de3f2a"


# ---------- addresses ----------

class FakeRequest:
    def __init__(self, host):
        self.headers = {}
        self.client = type("Client", (), {"host": host})()


def test_one_ipv6_network_is_one_visitor():
    first, second = client_ip(FakeRequest("2001:db8:1:2::1")), client_ip(FakeRequest("2001:db8:1:2:ffff::9"))

    assert first == second
    assert first != client_ip(FakeRequest("2001:db8:1:3::1"))


def test_ipv4_visitors_stay_apart_when_written_as_ipv6():
    assert client_ip(FakeRequest("::ffff:1.2.3.4")) == "1.2.3.4"
    assert client_ip(FakeRequest("::ffff:1.2.3.5")) == "1.2.3.5"
    assert client_ip(FakeRequest("1.2.3.4")) == "1.2.3.4"


# ---------- ids ----------

@pytest.mark.parametrize("method, path", [
    ("DELETE", "/api/conversations/{id}"),
    ("POST", "/api/conversations/{id}/continue"),
    ("DELETE", "/api/facts/{id}"),
])
def test_an_id_with_a_line_break_is_refused_and_never_logged(logged_in, caplog, fake_service, method, path):
    fake_service.calls.clear()

    with caplog.at_level(logging.INFO, logger="history"):
        answer = logged_in.request(method, path.format(id=CHAT + "%0A"), headers=ORIGIN)

    assert answer.status_code == 404
    assert fake_service.calls == []
    assert CHAT not in "".join(r.getMessage() for r in caplog.records if r.name == "history")


def test_a_chat_message_with_a_line_break_in_the_id_is_refused(logged_in, fake_service):
    with logged_in.websocket_connect("/ws/chat") as socket:
        socket.send_json({"query": "hi", "conversation_id": CHAT + "\n"})
        assert socket.receive_json() == {"error": "Invalid conversation id."}

    assert fake_service.calls == []


# ---------- request id ----------

def test_an_odd_request_id_header_is_replaced():
    from fastapi.testclient import TestClient

    with TestClient(main.app, raise_server_exceptions=False) as real:
        kept = real.get("/api/health", headers={"x-request-id": "trace-1"})
        odd = real.get("/api/health", headers={"x-request-id": "[records] fake line"})
        long = real.get("/api/health", headers={"x-request-id": "a" * 5000})

    assert kept.headers["x-request-id"] == "trace-1"
    assert odd.status_code == long.status_code == 200
    assert len(odd.headers["x-request-id"]) == len(long.headers["x-request-id"]) == 12


# ---------- connections without a login ----------

def closed_with(client):
    with pytest.raises(WebSocketDisconnect) as closed:
        with client.websocket_connect("/ws/chat") as socket:
            socket.receive_json()
    return closed.value.code


def test_connections_from_one_address_are_limited(client, monkeypatch):
    looked_up = []
    monkeypatch.setattr(websocket, "ws_connect_limiter", SlidingWindowRateLimiter(max_events=2, window_seconds=60))
    monkeypatch.setattr(websocket, "get_session_user_id", lambda db, token: looked_up.append(token))
    client.cookies.set(websocket.SESSION_COOKIE_NAME, "made-up")

    assert [closed_with(client) for _ in range(4)] == [4401, 4401, 4429, 4429]
    assert len(looked_up) == 2


def test_a_connection_with_no_cookie_costs_no_database_lookup(client, monkeypatch):
    monkeypatch.setattr(websocket, "get_session_user_id", lambda db, token: pytest.fail("looked up"))

    assert closed_with(client) == 4401
