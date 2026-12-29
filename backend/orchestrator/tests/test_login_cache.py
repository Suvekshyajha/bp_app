"""Logins remembered in Redis: fewer questions to the database, and a login that ended stays ended."""

import time

import fakeredis
import pytest
import redis
from fastapi.testclient import TestClient
from sqlalchemy import event

import account_delete
import admin
import auth
import login_cache
import main
import models
import rate_limit
import redis_store
from conftest import login, make_user
from database import get_db

HEADERS = {"Origin": auth.ALLOWED_ORIGINS[0]}


@pytest.fixture(autouse=True)
def store(monkeypatch):
    server = fakeredis.FakeRedis()
    monkeypatch.setenv("REDIS_URL", "redis://:a-password@127.0.0.1:6379/0")
    monkeypatch.setattr(redis_store, "_connect", lambda url: server)
    monkeypatch.setattr(auth, "COOKIE_SECURE", False)
    monkeypatch.setattr(auth, "COOKIE_SAMESITE", "lax")
    redis_store.forget_client()
    login_cache._untold.clear()

    for limiter in vars(rate_limit).values():
        if isinstance(limiter, rate_limit.SlidingWindowRateLimiter):
            limiter._events.clear()

    yield server
    redis_store.forget_client()
    login_cache._untold.clear()


@pytest.fixture
def api(session_factory, monkeypatch):
    def override_get_db():
        with session_factory() as session:
            yield session

    monkeypatch.setitem(main.app.dependency_overrides, get_db, override_get_db)

    return TestClient(main.app, headers=HEADERS)


@pytest.fixture
def asked(engine):
    """The statements sent to the database."""

    found = []
    event.listen(engine, "before_cursor_execute", lambda *more: found.append(more[2]))

    return found


def signed_in(api, db, name="alice"):
    user = make_user(db, name)

    return user, login(api, db, user)


class Down:
    def __getattr__(self, _):
        raise redis.ConnectionError("x")


def go_down(monkeypatch):
    monkeypatch.setattr(redis_store, "_connect", lambda url: Down())
    redis_store.forget_client()


def come_back(monkeypatch, server):
    monkeypatch.setattr(redis_store, "_connect", lambda url: server)
    redis_store.forget_client()


def test_the_next_request_asks_the_database_only_for_the_user(api, db, asked):
    signed_in(api, db)
    asked.clear()
    assert api.get("/api/conversations").status_code == 200
    first = len(asked)
    asked.clear()
    assert api.get("/api/conversations").status_code == 200

    assert first == 6 and len(asked) == 1 and "FROM users" in asked[0]


def test_the_system_page_shows_how_often_it_helped(api, db):
    from common import metrics

    signed_in(api, db)
    for _ in range(4):
        api.get("/api/conversations")

    counted = metrics.resilience.snapshot()["caches"]["logins"]
    assert (counted["hits"], counted["misses"]) == (3, 1)


def test_only_hashes_and_the_user_id_are_kept_and_not_for_long(api, db, store):
    user, token = signed_in(api, db)
    api.get("/api/me")

    key = f"login:session:{auth._hash_token(token)}"
    assert [one.decode() for one in store.keys("login:*")] == [key]
    assert store.get(key).decode() == user.id
    assert 0 < store.pttl(key) <= 30_000


@pytest.mark.parametrize("end", [
    lambda api, db, user, token: api.post("/api/logout"),
    lambda api, db, user, token: auth.end_all_sessions(db, user.id),
    lambda api, db, user, token: api.delete(f"/api/account/devices/{api.get('/api/account/devices').json()['devices'][0]['id']}"),
    lambda api, db, user, token: login_from_elsewhere(db, user).post("/api/account/devices/end-others"),
    lambda api, db, user, token: account_delete.begin(db, user),
    lambda api, db, user, token: admin.block_user(user.id, admin=make_user(db, "boss"), db=db),
    lambda api, db, user, token: admin.reset_password(user.id, admin=make_user(db, "boss"), db=db),
], ids=["logout", "all sessions", "one device", "other devices", "account deleted", "blocked", "password reset"])
def test_a_login_that_ends_is_over_at_once(api, db, end):
    user, token = signed_in(api, db)
    assert api.get("/api/me").status_code == 200
    assert login_cache.user_of(auth._hash_token(token)) == user.id

    end(api, db, user, token)

    stale = TestClient(main.app, headers=HEADERS)
    stale.cookies.set(auth.SESSION_COOKIE_NAME, token)
    assert stale.get("/api/me").status_code == 401


def login_from_elsewhere(db, user):
    other = TestClient(main.app, headers=HEADERS)
    login(other, db, user)

    return other


def test_a_slow_request_cannot_put_an_ended_login_back(api, db):
    user, token = signed_in(api, db)
    session_id = auth._hash_token(token)
    assert auth.get_session_user_id(db, token) == user.id  # the slow request has looked...
    api.post("/api/logout")                                # ...the user logs out...
    login_cache.remember(session_id, user.id, 600)         # ...and it goes on

    assert login_cache.user_of(session_id) is None

    login_cache.remember("another", user.id, 600)
    login_cache.end_user(user.id)
    login_cache.remember("another", user.id, 600)
    assert login_cache.user_of("another") is None


def test_an_end_that_redis_did_not_hear_of_still_counts_here(api, db, store, monkeypatch):
    user, token = signed_in(api, db)
    api.get("/api/me")

    go_down(monkeypatch)
    assert api.post("/api/logout").status_code == 200
    auth.end_all_sessions(db, user.id)
    come_back(monkeypatch, store)

    assert store.get(f"login:session:{auth._hash_token(token)}")  # the copy is still there
    assert login_cache.user_of(auth._hash_token(token)) is None


def test_without_redis_everything_works(api, db, monkeypatch):
    go_down(monkeypatch)
    user, _ = signed_in(api, db)

    assert api.get("/api/me").json()["user_id"] == user.id
    assert api.post("/api/logout").status_code == 200


def test_an_account_that_owes_a_new_password_is_never_remembered(api, db, store):
    user, _ = signed_in(api, db)
    db.add(models.PasswordReset(user_id=user.id))
    db.commit()

    assert api.get("/api/me").status_code == 200
    assert api.get("/api/conversations").status_code == 403
    assert store.keys("login:session:*") == []


def test_a_login_is_never_remembered_past_its_end(api, db, store, monkeypatch):
    monkeypatch.setattr(auth, "SESSION_MINUTES", 1)
    signed_in(api, db)
    api.get("/api/me")

    assert store.keys("login:session:*") == []


def test_it_can_be_switched_off(api, db, store, monkeypatch):
    monkeypatch.setenv("LOGIN_CACHE_SECONDS", "0")
    signed_in(api, db)
    api.get("/api/me")

    assert store.keys("login:*") == []


def test_a_copy_ends_by_itself(api, db, monkeypatch):
    monkeypatch.setenv("LOGIN_CACHE_SECONDS", "0.05")
    _, token = signed_in(api, db)
    api.get("/api/me")
    time.sleep(0.1)

    assert login_cache.user_of(auth._hash_token(token)) is None


def test_the_chat_connection_notices_a_logout(api, db, session_factory, monkeypatch):
    import websocket

    monkeypatch.setattr(websocket, "SessionLocal", session_factory)
    signed_in(api, db)
    api.get("/api/me")

    with api.websocket_connect("/ws/chat") as socket:
        socket.send_json({"type": "ping"})
        assert socket.receive_json() == {"type": "pong"}
        api.post("/api/logout")
        socket.send_json({"type": "ping"})
        assert socket.receive()["code"] == websocket.WS_AUTH_FAILED
