"""Fixes from the security audit: login limits (F-03, F-04), request size
(F-05), erasing a deleted document's text (F-07) and per-user limits (F-10)."""

import asyncio

import grpc
import httpx
import pytest
from fastapi.testclient import TestClient

import auth
import main
import models
import rate_limit
from database import get_db

ORIGIN = {"origin": "http://localhost:5173"}
EMAIL = "victim@example.com"
PASSWORD = "correct-horse-battery"
LIMITERS = [
    "login_ip_limiter", "login_failure_limiter", "login_account_limiter",
    "signup_ip_limiter", "api_ip_limiter",
]


@pytest.fixture(autouse=True)
def clean_limiters(monkeypatch):
    monkeypatch.setattr(rate_limit, "TRUST_CLOUDFLARE", True)
    for name in LIMITERS:
        getattr(rate_limit, name)._events.clear()
    yield
    for name in LIMITERS:
        getattr(rate_limit, name)._events.clear()


@pytest.fixture
def app_db(session_factory):
    def override():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    main.app.dependency_overrides[get_db] = override
    with session_factory() as db:
        db.add(models.User(id="u-victim", username="v", email=EMAIL,
                           password_hash=auth.hash_password(PASSWORD)))
        db.commit()
    yield
    main.app.dependency_overrides.pop(get_db, None)


def login(api, password, ip):
    return api.post("/api/login", json={"email": EMAIL, "password": password},
                    headers={**ORIGIN, "cf-connecting-ip": ip})


# ---------- F-03 and F-04 ----------

@pytest.mark.asyncio
async def test_parallel_guesses_cannot_pass_the_account_limit(app_db, monkeypatch):
    monkeypatch.setattr(rate_limit.login_account_limiter, "max_events", 8)
    transport = httpx.ASGITransport(app=main.app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
        replies = await asyncio.gather(*(
            api.post("/api/login", json={"email": EMAIL, "password": f"guess-{n}"},
                     headers={**ORIGIN, "cf-connecting-ip": f"10.0.0.{n + 1}"})
            for n in range(30)
        ))

    assert [r.status_code for r in replies].count(401) == 8


@pytest.mark.asyncio
async def test_parallel_guesses_from_one_address_stop_at_five(app_db):
    transport = httpx.ASGITransport(app=main.app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
        replies = await asyncio.gather(*(
            api.post("/api/login", json={"email": EMAIL, "password": f"guess-{n}"},
                     headers={**ORIGIN, "cf-connecting-ip": "10.9.9.9"})
            for n in range(9)
        ))

    assert [r.status_code for r in replies].count(401) == 5


def test_a_strangers_failures_do_not_lock_the_owner_out(app_db):
    api = TestClient(main.app)

    for _ in range(6):
        login(api, "wrong", "203.0.113.9")

    assert login(api, PASSWORD, "198.51.100.7").status_code == 200
    assert login(api, PASSWORD, "203.0.113.9").status_code == 429


# ---------- F-05 ----------

def test_a_large_json_body_is_refused_with_cors_headers(app_db):
    api = TestClient(main.app)
    response = api.post("/api/login", content=b'{"email":"' + b"a" * 200_000 + b'"}',
                        headers={**ORIGIN, "content-type": "application/json"})

    assert response.status_code == 413
    assert response.headers["access-control-allow-origin"] == ORIGIN["origin"]


def test_a_large_body_without_a_length_is_refused_too(app_db):
    api = TestClient(main.app)

    def pieces():
        for _ in range(20):
            yield b"x" * 10_000

    response = api.post("/api/login", content=pieces(),
                        headers={**ORIGIN, "content-type": "application/json"})

    assert response.status_code == 413


def test_uploads_keep_their_own_larger_limit(app_db):
    api = TestClient(main.app)
    response = api.post("/api/documents", headers=ORIGIN,
                        files={"file": ("a.txt", b"x" * 300_000, "text/plain")})

    assert response.status_code == 401  # reached the route


def test_an_endless_password_is_refused(app_db):
    api = TestClient(main.app)

    assert login(api, "p" * 2000, "10.0.0.5").status_code == 422
    signup = api.post("/api/signup", headers=ORIGIN, json={
        "username": "new", "email": "new@example.com", "password": "p" * 2000})
    assert signup.status_code == 422


# ---------- F-07 ----------

DOCUMENT = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


@pytest.fixture
def calls(monkeypatch):
    import documents

    seen = []

    async def erase(user_id, document_id):
        seen.append(("chat", user_id, document_id))

    async def delete(user_id, document_id):
        seen.append(("ingest", user_id, document_id))

    monkeypatch.setattr(documents.chat_client, "erase_document", erase, raising=False)
    monkeypatch.setattr(documents.ingest_client, "delete_document", delete)
    return seen


@pytest.fixture
def signed_in():
    user = models.User(id="u1", username="u", email="u@example.com", password_hash="x")
    main.app.dependency_overrides[auth.get_current_user] = lambda: user
    yield TestClient(main.app, headers=ORIGIN)
    main.app.dependency_overrides.pop(auth.get_current_user, None)


def test_deleting_a_document_erases_it_from_chats_first(signed_in, calls):
    assert signed_in.delete(f"/api/documents/{DOCUMENT}").status_code == 204
    assert calls == [("chat", "u1", DOCUMENT), ("ingest", "u1", DOCUMENT)]


def test_if_the_erase_fails_the_document_is_kept_for_a_retry(signed_in, calls, monkeypatch):
    import documents

    async def down(user_id, document_id):
        raise documents.chat_client.ChatServiceError(grpc.StatusCode.UNAVAILABLE, "down")

    monkeypatch.setattr(documents.chat_client, "erase_document", down, raising=False)

    assert signed_in.delete(f"/api/documents/{DOCUMENT}").status_code == 503
    assert calls == []


# ---------- F-10 ----------

def test_changes_that_cost_an_ai_call_are_limited_per_user(signed_in, monkeypatch):
    monkeypatch.setattr(rate_limit.ai_write_limiter, "max_events", 2)
    rate_limit.ai_write_limiter._events.clear()
    import history

    async def create(user_id, content):
        return {"id": "f"}

    monkeypatch.setattr(history.chat_client, "create_fact", create, raising=False)
    codes = [signed_in.post("/api/facts", json={"content": "likes tea"}).status_code for _ in range(3)]
    rate_limit.ai_write_limiter._events.clear()

    assert codes == [201, 201, 429]


def test_a_daily_message_limit_exists():
    assert rate_limit.chat_daily_limiter.window_seconds == 86400
    assert rate_limit.chat_daily_limiter.max_events == 300
