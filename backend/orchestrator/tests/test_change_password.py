"""Changing the password: the checks, the other devices signed out, and no password in the logs."""

import logging
import uuid

import pytest
from fastapi.testclient import TestClient

import auth
import main
import models
import rate_limit
import reset_tokens
from database import get_db

EMAIL = "alice@example.com"
OLD = "correct-horse-battery"
NEW = "a-brand-new-passphrase-7"
ORIGIN = "http://localhost:5173"


@pytest.fixture(autouse=True)
def plain_cookies(monkeypatch):
    """The test client speaks plain http: whatever a developer's .env says, the cookie must be sendable."""

    monkeypatch.setattr(auth, "COOKIE_SECURE", False)
    monkeypatch.setattr(auth, "COOKIE_SAMESITE", "lax")


@pytest.fixture(autouse=True)
def clean_limiters():
    for name in ("login_ip_limiter", "login_failure_limiter", "login_account_limiter",
                 "password_change_limiter", "api_ip_limiter"):
        getattr(rate_limit, name)._events.clear()

    yield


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


def make_account(db, email=EMAIL, password=OLD, name="alice"):
    user = models.User(id=str(uuid.uuid4()), username=name, email=email, password_hash=auth.hash_password(password))
    db.add(user)
    db.commit()

    return user


def sign_in(client, email=EMAIL, password=OLD):
    reply = client.post("/api/login", json={"email": email, "password": password}, headers={"Origin": ORIGIN})
    assert reply.status_code == 200

    return client.cookies.get(auth.SESSION_COOKIE_NAME)


def change(client, current=OLD, new=NEW):
    return client.post(
        "/api/change-password", json={"current_password": current, "new_password": new}, headers={"Origin": ORIGIN},
    )


def can_log_in(client, password, email=EMAIL):
    other = TestClient(main.app)

    return other.post("/api/login", json={"email": email, "password": password}, headers={"Origin": ORIGIN}).status_code == 200


# ---------- it works ----------

def test_the_new_password_works_and_the_old_one_does_not(api, db):
    make_account(db)
    sign_in(api)

    reply = change(api)

    assert reply.status_code == 200 and reply.json()["message"] == "Password changed."
    assert reply.headers["Cache-Control"] == "no-store"
    assert can_log_in(api, NEW) is True
    assert can_log_in(api, OLD) is False


def test_other_devices_are_signed_out_and_this_one_stays_in(api, db):
    make_account(db)
    phone = TestClient(main.app)
    sign_in(phone)
    old_cookie = sign_in(api)

    reply = change(api)

    assert reply.json()["signed_out_other_devices"] == 1
    assert phone.get("/api/me").status_code == 401           # the other device is out
    assert api.get("/api/me").status_code == 200              # this one is still in...
    assert api.cookies.get(auth.SESSION_COOKIE_NAME) != old_cookie  # ...with a new cookie

    stale = TestClient(main.app)
    stale.cookies.set(auth.SESSION_COOKIE_NAME, old_cookie)
    assert stale.get("/api/me").status_code == 401            # the old cookie no longer works


def test_another_users_sessions_are_not_touched(api, db):
    make_account(db)
    make_account(db, email="bob@example.com", name="bob")
    bob = TestClient(main.app)
    sign_in(bob, "bob@example.com")
    sign_in(api)

    change(api)

    assert bob.get("/api/me").status_code == 200


# ---------- the checks ----------

@pytest.mark.parametrize("new", ["short", "password1", "12345678", "a" * 1025])
def test_a_bad_new_password_is_refused_and_nothing_changes(api, db, new):
    make_account(db)
    sign_in(api)

    assert change(api, new=new).status_code in (400, 422)
    assert can_log_in(api, OLD) is True


def test_the_same_password_is_refused(api, db):
    make_account(db)
    sign_in(api)

    reply = change(api, current=OLD, new=OLD)

    assert reply.status_code == 400 and "different" in reply.json()["detail"]


def test_a_wrong_current_password_is_refused(api, db):
    make_account(db)
    sign_in(api)

    reply = change(api, current="not-my-password")

    assert reply.status_code == 400 and reply.json()["detail"] == "Your current password is not right."
    assert can_log_in(api, OLD) is True and can_log_in(api, NEW) is False


def test_guessing_the_current_password_is_stopped(api, db, monkeypatch):
    monkeypatch.setattr(rate_limit.password_change_limiter, "max_events", 3)
    make_account(db)
    sign_in(api)

    for _ in range(3):
        assert change(api, current="guess").status_code == 400

    blocked = change(api)  # even the right password waits

    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) >= 1
    assert can_log_in(api, NEW) is False


def test_a_right_password_clears_the_wrong_tries(api, db, monkeypatch):
    monkeypatch.setattr(rate_limit.password_change_limiter, "max_events", 3)
    make_account(db)
    sign_in(api)

    for _ in range(2):
        change(api, current="guess")

    assert change(api, new=NEW).status_code == 200
    assert change(api, current=NEW, new="yet-another-passphrase-9").status_code == 200


def test_the_wrong_tries_of_one_user_do_not_lock_another(api, db, monkeypatch):
    monkeypatch.setattr(rate_limit.password_change_limiter, "max_events", 1)
    make_account(db)
    make_account(db, email="bob@example.com", name="bob")
    bob = TestClient(main.app)
    sign_in(bob, "bob@example.com")
    sign_in(api)

    change(api, current="guess")

    assert change(bob, current=OLD, new="bobs-new-passphrase-3").status_code == 200  # bob is not locked out


def test_not_signed_in_is_refused(api, db):
    make_account(db)

    assert change(api).status_code == 401


def test_a_request_from_another_site_is_refused(api, db):
    make_account(db)
    sign_in(api)

    reply = api.post(
        "/api/change-password", json={"current_password": OLD, "new_password": NEW},
        headers={"Origin": "https://evil.example"},
    )

    assert reply.status_code == 403
    assert can_log_in(api, NEW) is False


# ---------- nothing secret is written down ----------

def test_no_password_or_hash_reaches_the_logs(api, db, caplog):
    user = make_account(db)
    sign_in(api)

    with caplog.at_level(logging.DEBUG):
        change(api, current="not-my-password")
        change(api)

    shown = caplog.text

    for secret in (OLD, NEW, "not-my-password", user.password_hash, db.get(models.User, user.id).password_hash):
        assert secret not in shown

    assert "Password changed: user=" in shown


def test_a_reset_link_sent_before_the_change_is_worth_nothing(api, db):
    user = make_account(db)
    token = reset_tokens.issue(db, user.id)
    sign_in(api)
    assert change(api).status_code == 200

    reply = api.post("/api/reset-password", json={"token": token, "new_password": "yet-another-Pass-7"}, headers={"Origin": ORIGIN})

    assert reply.status_code == 400
    assert can_log_in(api, NEW) is True
