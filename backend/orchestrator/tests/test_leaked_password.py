"""Passwords from known leaks are refused, only five characters of a hash ever leave, and no answer means accepted."""

import hashlib
import logging
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

import auth
import main
import models
import passwords
import rate_limit
import reset_tokens
from common import resilience
from database import get_db

LEAKED = "leaked-but-not-common-9"
FINE = "a-brand-new-passphrase-7"
HASH = hashlib.sha1(LEAKED.encode()).hexdigest().upper()
ORIGIN = {"Origin": "http://localhost:5173"}


@pytest.fixture
def service(monkeypatch):
    """Stands in for the Pwned Passwords service. Change `answer` to change what it does."""

    class Service:
        requests = []
        rows = f"0018A45C4D1DEF81644B54AB7F969B88D65:1\r\n{HASH[5:]}:42\r\n"
        status = 200
        error = None

        def __call__(self, request):
            self.requests.append(request)

            if self.error:
                raise self.error

            return httpx.Response(self.status, text=self.rows)

    one = Service()
    one.requests = []
    monkeypatch.setenv("PWNED_CHECK", "true")
    monkeypatch.setattr(passwords, "_transport", httpx.MockTransport(one))
    return one


def test_a_leaked_password_is_found_and_only_five_characters_leave(service):
    assert passwords.is_leaked(LEAKED) is True

    sent = service.requests[0]
    assert str(sent.url) == f"https://api.pwnedpasswords.com/range/{HASH[:5]}"
    assert sent.headers["Add-Padding"] == "true"
    assert HASH[5:] not in str(sent.url) + str(sent.headers) and sent.read() == b""


def test_a_password_that_is_not_in_the_answer_is_fine(service):
    assert passwords.is_leaked(FINE) is False


def test_a_padding_row_is_no_match(service):
    service.rows = f"{HASH[5:]}:0\r\n"
    assert passwords.is_leaked(LEAKED) is False


@pytest.mark.parametrize("change", [
    {"error": httpx.ReadTimeout("slow")}, {"error": httpx.ConnectError("down")}, {"status": 503}, {"status": 429},
    {"rows": "<html>not what we asked for: at all</html>"}, {"rows": f"{HASH[5:]}:many"},
])
def test_without_a_usable_answer_the_password_is_accepted(service, change):
    for name, value in change.items():
        setattr(service, name, value)

    assert passwords.is_leaked(LEAKED) is False


def test_a_service_that_is_down_is_not_asked_every_time(service):
    service.error = httpx.ConnectTimeout("down")

    for _ in range(20):
        passwords.is_leaked(LEAKED)

    assert len(service.requests) == resilience.DEFAULT_BREAKER_FAILURES


def test_it_can_be_turned_off(service, monkeypatch):
    monkeypatch.setenv("PWNED_CHECK", "false")
    assert passwords.is_leaked(LEAKED) is False and service.requests == []


def test_no_part_of_the_hash_reaches_the_log(service, caplog):
    logging.getLogger().setLevel(logging.INFO)

    with caplog.at_level(logging.INFO):
        passwords.is_leaked(LEAKED)

    assert HASH[:5] not in caplog.text and LEAKED not in caplog.text


# ---------- The three places a password is chosen ----------

@pytest.fixture
def api(session_factory, monkeypatch):
    monkeypatch.setattr(auth, "COOKIE_SECURE", False)
    monkeypatch.setattr(auth, "COOKIE_SAMESITE", "lax")

    for limiter in vars(rate_limit).values():
        if isinstance(limiter, rate_limit.SlidingWindowRateLimiter):
            limiter._events.clear()

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    main.app.dependency_overrides[get_db] = override_get_db
    yield TestClient(main.app, headers=ORIGIN)
    main.app.dependency_overrides.pop(get_db, None)


def sign_up(api, password):
    return api.post("/api/signup", json={"username": "Asha", "email": "asha@example.com", "password": password})


def test_sign_up_refuses_it_and_makes_no_account(api, db, service):
    answer = sign_up(api, LEAKED)

    assert answer.status_code == 400 and "leak" in answer.json()["detail"]
    assert db.query(models.User).count() == 0
    assert sign_up(api, FINE).status_code == 200


def test_changing_to_it_is_refused(api, service):
    sign_up(api, FINE)
    answer = api.post("/api/change-password", json={"current_password": FINE, "new_password": LEAKED})

    assert answer.status_code == 400 and "leak" in answer.json()["detail"]


def test_a_wrong_current_password_asks_nobody(api, service):
    sign_up(api, FINE)
    before = len(service.requests)
    api.post("/api/change-password", json={"current_password": "wrong", "new_password": LEAKED})

    assert len(service.requests) == before


def test_a_refused_reset_does_not_spend_the_link(api, db, service):
    user = models.User(id=str(uuid.uuid4()), username="a", email="a@example.com", password_hash=auth.hash_password(FINE))
    db.add(user)
    db.commit()
    token = reset_tokens.issue(db, user.id)

    assert api.post("/api/reset-password", json={"token": token, "new_password": LEAKED}).status_code == 400
    assert api.post("/api/reset-password", json={"token": token, "new_password": "another-fine-phrase-3"}).status_code == 200
