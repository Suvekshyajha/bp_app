"""IP and account rate limits: login, sign-up and every API request.

These run against the real app (main.app, with its middleware and auth
routes) on a throw-away database.
"""

import pytest
from fastapi.testclient import TestClient

import auth
import main
import rate_limit
from database import get_db
from rate_limit import SlidingWindowRateLimiter, client_ip


EMAIL = "alice@example.com"
PASSWORD = "correct-horse-battery"
ORIGIN = "http://localhost:5173"  # allowed by the default CORS_ORIGINS

LIMITERS = [
    "login_ip_limiter",
    "signup_ip_limiter",
    "login_failure_limiter",
    "login_account_limiter",
    "api_ip_limiter",
]


@pytest.fixture(autouse=True)
def clean_limiters():
    """Every test starts with empty counters (the limiters are module-wide)."""

    for name in LIMITERS:
        getattr(rate_limit, name)._events.clear()

    yield

    for name in LIMITERS:
        getattr(rate_limit, name)._events.clear()


@pytest.fixture
def api(session_factory):
    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    main.app.dependency_overrides[get_db] = override_get_db
    yield TestClient(main.app)
    main.app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def account(db):
    import uuid

    import models

    db.add(models.User(
        id=str(uuid.uuid4()),
        username="alice",
        email=EMAIL,
        password_hash=auth.hash_password(PASSWORD),
    ))
    db.commit()


def shrink(monkeypatch, name, max_events):
    """Make one limiter tiny for a test."""

    monkeypatch.setattr(getattr(rate_limit, name), "max_events", max_events)


def login(api, password=PASSWORD, email=EMAIL, ip=None):
    # Origin as a browser on the frontend sends it (the CSRF check needs it)
    headers = {"Origin": ORIGIN}
    if ip:
        headers["cf-connecting-ip"] = ip
    return api.post("/api/login", json={"email": email, "password": password}, headers=headers)


def signup(api, n):
    return api.post("/api/signup", headers={"Origin": ORIGIN}, json={
        "username": f"user{n}", "email": f"user{n}@example.com", "password": "long-password-1",
    })


# ---------- the limiter itself ----------

def test_check_counts_nothing_and_record_counts_one():
    limiter = SlidingWindowRateLimiter(max_events=2, window_seconds=60)

    assert limiter.check("k") == (True, 0.0)
    limiter.record("k")
    limiter.record("k")

    allowed, wait = limiter.check("k")
    assert not allowed and wait > 0

    limiter.reset("k")
    assert limiter.check("k") == (True, 0.0)


def test_old_events_leave_the_window():
    now = [0.0]
    limiter = SlidingWindowRateLimiter(max_events=1, window_seconds=10, clock=lambda: now[0])

    limiter.record("k")
    assert not limiter.check("k")[0]

    now[0] = 10.5
    assert limiter.check("k")[0]


# ---------- the visitor's address ----------

class FakeRequest:
    def __init__(self, headers=None, host="10.0.0.1"):
        self.headers = headers or {}
        self.client = type("Client", (), {"host": host})() if host else None


def test_cloudflare_header_is_ignored_unless_trusted(monkeypatch):
    monkeypatch.setattr(rate_limit, "TRUST_CLOUDFLARE", False)

    assert client_ip(FakeRequest({"cf-connecting-ip": "1.2.3.4"})) == "10.0.0.1"


def test_cloudflare_header_is_used_when_trusted(monkeypatch):
    monkeypatch.setattr(rate_limit, "TRUST_CLOUDFLARE", True)

    assert client_ip(FakeRequest({"cf-connecting-ip": "1.2.3.4"})) == "1.2.3.4"
    assert client_ip(FakeRequest({"cf-connecting-ip": "2001:db8::1"})) == "2001:db8::/64"  # one network, one visitor


@pytest.mark.parametrize("bad", ["", "not-an-ip", "1.2.3.4, 5.6.7.8", "999.1.1.1"])
def test_a_bad_cloudflare_header_falls_back_to_the_connection(monkeypatch, bad):
    monkeypatch.setattr(rate_limit, "TRUST_CLOUDFLARE", True)

    assert client_ip(FakeRequest({"cf-connecting-ip": bad})) == "10.0.0.1"


def test_x_forwarded_for_is_never_trusted(monkeypatch):
    monkeypatch.setattr(rate_limit, "TRUST_CLOUDFLARE", True)

    assert client_ip(FakeRequest({"x-forwarded-for": "1.2.3.4"})) == "10.0.0.1"


def test_no_connection_info_gives_a_fixed_key(monkeypatch):
    monkeypatch.setattr(rate_limit, "TRUST_CLOUDFLARE", False)

    assert client_ip(FakeRequest(host=None)) == "unknown"


# ---------- login: per address ----------

def test_login_is_limited_per_address(api, account, monkeypatch):
    shrink(monkeypatch, "login_ip_limiter", 3)

    for _ in range(3):
        assert login(api, password="wrong").status_code == 401

    blocked = login(api)  # even the right password waits
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert "login attempts" in blocked.json()["detail"]


def test_each_address_has_its_own_login_count(api, account, monkeypatch):
    monkeypatch.setattr(rate_limit, "TRUST_CLOUDFLARE", True)
    shrink(monkeypatch, "login_ip_limiter", 1)

    assert login(api, ip="1.1.1.1").status_code == 200
    assert login(api, ip="1.1.1.1").status_code == 429
    assert login(api, ip="2.2.2.2").status_code == 200


def test_a_faked_header_does_not_dodge_the_limit_when_untrusted(api, account, monkeypatch):
    monkeypatch.setattr(rate_limit, "TRUST_CLOUDFLARE", False)
    shrink(monkeypatch, "login_ip_limiter", 1)

    assert login(api, ip="1.1.1.1").status_code == 200
    assert login(api, ip="2.2.2.2").status_code == 429  # same real connection


# ---------- login: per account ----------

def test_failed_logins_lock_the_account_for_a_while(api, account, monkeypatch):
    shrink(monkeypatch, "login_failure_limiter", 3)

    for _ in range(3):
        assert login(api, password="wrong").status_code == 401

    blocked = login(api)  # the right password must wait too
    assert blocked.status_code == 429
    assert "this account" in blocked.json()["detail"]


def test_switching_addresses_does_not_reset_the_account_limit(api, account, monkeypatch):
    monkeypatch.setattr(rate_limit, "TRUST_CLOUDFLARE", True)
    shrink(monkeypatch, "login_account_limiter", 2)

    assert login(api, password="wrong", ip="1.1.1.1").status_code == 401
    assert login(api, password="wrong", ip="2.2.2.2").status_code == 401
    assert login(api, ip="3.3.3.3").status_code == 429


def test_a_successful_login_clears_the_failures(api, account, monkeypatch):
    shrink(monkeypatch, "login_failure_limiter", 2)

    assert login(api, password="wrong").status_code == 401
    assert login(api).status_code == 200
    assert login(api, password="wrong").status_code == 401
    assert login(api).status_code == 200  # only 1 failure since the success


def test_unknown_emails_are_limited_like_real_ones(api, monkeypatch):
    shrink(monkeypatch, "login_failure_limiter", 2)

    for _ in range(2):
        assert login(api, email="nobody@example.com").status_code == 401

    # Same answer as for a real account: nothing shows the account is missing
    assert login(api, email="nobody@example.com").status_code == 429


def test_the_account_limit_ignores_email_case(api, account, monkeypatch):
    shrink(monkeypatch, "login_failure_limiter", 1)

    assert login(api, password="wrong", email="ALICE@example.com").status_code == 401
    assert login(api, email="alice@EXAMPLE.com").status_code == 429


# ---------- sign-up ----------

def test_signup_is_limited_per_address(api, monkeypatch):
    shrink(monkeypatch, "signup_ip_limiter", 2)

    assert signup(api, 1).status_code == 200
    assert signup(api, 2).status_code == 200

    blocked = signup(api, 3)
    assert blocked.status_code == 429
    assert "sign-ups" in blocked.json()["detail"]
    assert int(blocked.headers["Retry-After"]) >= 1


# ---------- every API request ----------

def test_api_requests_are_limited_per_address(api, monkeypatch):
    shrink(monkeypatch, "api_ip_limiter", 3)

    for _ in range(3):
        assert api.get("/api/me").status_code == 401  # counted, not logged in

    blocked = api.get("/api/me")
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1


def test_health_checks_are_never_limited(api, monkeypatch):
    shrink(monkeypatch, "api_ip_limiter", 1)

    for _ in range(5):
        assert api.get("/api/health").status_code == 200


def test_preflight_requests_are_not_counted(api, monkeypatch):
    shrink(monkeypatch, "api_ip_limiter", 1)
    preflight = {"Origin": ORIGIN, "Access-Control-Request-Method": "GET"}

    for _ in range(3):
        assert api.options("/api/me", headers=preflight).status_code == 200

    assert api.get("/api/me").status_code == 401  # the first real request


def test_the_429_carries_cors_headers_so_the_browser_can_read_it(api, monkeypatch):
    shrink(monkeypatch, "api_ip_limiter", 1)

    api.get("/api/me", headers={"Origin": ORIGIN})
    blocked = api.get("/api/me", headers={"Origin": ORIGIN})

    assert blocked.status_code == 429
    assert blocked.headers.get("access-control-allow-origin") == ORIGIN


def test_the_websocket_is_not_counted_as_an_api_request(api, monkeypatch):
    shrink(monkeypatch, "api_ip_limiter", 1)

    assert api.get("/api/me").status_code == 401
    assert api.get("/api/me").status_code == 429  # the API limit is reached...

    # ...but /ws/chat is not under /api, so it is never refused with that 429
    # (without a login it closes by itself, which is fine here)
    try:
        with api.websocket_connect("/ws/chat", headers={"Origin": ORIGIN}):
            pass
    except Exception as error:
        assert "429" not in str(error)
