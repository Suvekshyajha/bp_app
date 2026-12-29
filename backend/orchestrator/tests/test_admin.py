"""Blocking accounts and the administrator's routes: who may use them, what they do, and what they leave out."""

import logging
import uuid

import pytest
from fastapi.testclient import TestClient

import admin
import auth
import main
import models
import rate_limit
import reset_tokens
from database import get_db

ADMIN = "boss@example.com"
OTHER_ADMIN = "other-admin@example.com"
USER = "alice@example.com"
OTHER = "bob@example.com"
PASSWORD = "correct-horse-battery"
NEW = "a-brand-new-passphrase-7"
ORIGIN = "http://localhost:5173"


@pytest.fixture(autouse=True)
def plain_cookies(monkeypatch):
    monkeypatch.setattr(auth, "COOKIE_SECURE", False)
    monkeypatch.setattr(auth, "COOKIE_SAMESITE", "lax")
    monkeypatch.delenv("ADMIN_EMAILS", raising=False)


@pytest.fixture(autouse=True)
def clean_limiters():
    for name in ("login_ip_limiter", "login_failure_limiter", "login_account_limiter",
                 "password_change_limiter", "api_ip_limiter", "chat_daily_limiter", "signup_ip_limiter"):
        getattr(rate_limit, name)._events.clear()

    yield


@pytest.fixture
def db(session_factory):
    session = session_factory()
    yield session
    session.close()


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


def make(db, email, name="n", password=PASSWORD):
    user = models.User(id=str(uuid.uuid4()), username=name, email=email, password_hash=auth.hash_password(password))
    db.add(user)
    db.commit()

    if email in (ADMIN, OTHER_ADMIN):
        db.add(models.AdminUser(user_id=user.id))
        db.commit()

    return user


def login(client, email, password=PASSWORD):
    return client.post("/api/login", json={"email": email, "password": password}, headers={"Origin": ORIGIN})


def signed_in(email, password=PASSWORD):
    client = TestClient(main.app)
    assert login(client, email, password).status_code == 200
    return client


def post(client, path, **body):
    return client.post("/api" + path, json=body or None, headers={"Origin": ORIGIN})


class TestWhoIsAnAdministrator:
    def test_signing_up_with_an_ADMIN_EMAILS_address_grants_nothing(self, api, monkeypatch):
        monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
        client = TestClient(main.app)

        reply = post(client, "/signup", username="evil", email=ADMIN, password=PASSWORD)

        assert reply.status_code == 200
        assert reply.json()["is_admin"] is False
        assert client.get("/api/me").json()["is_admin"] is False
        assert client.get("/api/admin/users").status_code == 404

    def test_an_account_that_is_not_loaded_from_a_database_is_not_one(self):
        assert auth.is_admin(models.User(id="x", username="n", email=ADMIN, password_hash="h")) is False

    @pytest.mark.parametrize("value, warned", [(ADMIN, True), (" ", False)])
    def test_a_leftover_ADMIN_EMAILS_is_pointed_out_without_the_address(self, monkeypatch, caplog, value, warned):
        monkeypatch.setenv("ADMIN_EMAILS", value)

        auth.warn_about_admin_emails()

        assert ("make_admin.py" in caplog.text) is warned
        assert ADMIN not in caplog.text

    def test_me_says_whether_you_are_one(self, api, db):
        make(db, ADMIN)
        make(db, USER)

        assert signed_in(ADMIN).get("/api/me").json()["is_admin"] is True
        assert signed_in(USER).get("/api/me").json()["is_admin"] is False

    def test_an_ordinary_user_gets_a_404_not_a_403_on_every_admin_route(self, api, db):
        make(db, USER)
        target = make(db, OTHER)
        client = signed_in(USER)

        assert client.get("/api/admin/users").status_code == 404
        assert client.get("/api/admin/metrics").status_code == 404
        for action in ("block", "unblock", "reset-password"):
            assert post(client, f"/admin/users/{target.id}/{action}").status_code == 404

        assert db.query(models.BlockedUser).count() == 0

    def test_not_signed_in_is_401(self, api):
        assert TestClient(main.app).get("/api/admin/users").status_code == 401
        assert TestClient(main.app).get("/api/admin/metrics").status_code == 401

    def test_an_administrator_gets_the_numbers_of_every_service(self, api, db, monkeypatch):
        for service in admin.system_metrics.SERVICES:
            monkeypatch.setenv(f"{service.upper()}_METRICS_URL", "http://127.0.0.1:1")
        make(db, ADMIN)

        reply = signed_in(ADMIN).get("/api/admin/metrics")

        assert [one["status"] for one in reply.json()["services"]] == ["up", "down", "down", "down", "down"]
        assert reply.headers["cache-control"] == "no-store"


class TestTheList:
    def test_it_shows_numbers_per_account_and_never_a_password(self, api, db):
        make(db, ADMIN, "boss")
        alice = make(db, USER, "alice")
        client = signed_in(ADMIN)
        signed_in(USER)
        for _ in range(3):
            rate_limit.chat_daily_limiter.allow(alice.id)

        reply = client.get("/api/admin/users")
        body = reply.json()
        row = next(item for item in body["users"] if item["email"] == USER)

        assert reply.headers["cache-control"] == "no-store"
        assert body["total"] == 2
        assert body["daily_limit"] == rate_limit.chat_daily_limiter.max_events
        assert row["messages_today"] == 3
        assert row["open_sessions"] == 1
        assert row["is_blocked"] is False and row["is_admin"] is False
        assert next(item for item in body["users"] if item["email"] == ADMIN)["is_admin"] is True
        assert "hash" not in reply.text.lower()
        assert PASSWORD not in reply.text
        assert models.User.__table__.c.password_hash.name not in reply.text

    def test_only_these_fields_are_given(self, api, db):
        make(db, ADMIN)
        row = signed_in(ADMIN).get("/api/admin/users").json()["users"][0]

        assert set(row) == {"id", "username", "email", "is_admin", "is_blocked", "must_change_password",
                            "messages_today", "open_sessions"}

    def test_the_count_does_not_use_up_a_message(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        client = signed_in(ADMIN)

        for _ in range(3):
            client.get("/api/admin/users")

        assert rate_limit.chat_daily_limiter.count(alice.id) == 0


class TestBlocking:
    def test_a_blocked_account_loses_its_sessions_and_cannot_log_in(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        boss = signed_in(ADMIN)
        victim = signed_in(USER)

        assert post(boss, f"/admin/users/{alice.id}/block").json() == {"user_id": alice.id, "is_blocked": True}

        assert victim.get("/api/me").status_code == 401
        refused = login(TestClient(main.app), USER)
        assert refused.status_code == 403
        assert refused.json()["detail"] == "This account is blocked."

    def test_a_wrong_password_on_a_blocked_account_looks_like_any_other_wrong_password(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        post(signed_in(ADMIN), f"/admin/users/{alice.id}/block")

        wrong = login(TestClient(main.app), USER, "not-the-password")
        unknown = login(TestClient(main.app), "nobody@example.com", "not-the-password")

        assert wrong.status_code == unknown.status_code == 401
        assert wrong.json() == unknown.json()

    def test_a_session_left_open_is_refused_even_without_the_cleanup(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        victim = signed_in(USER)

        db.add(models.BlockedUser(user_id=alice.id))  # blocked, but its session row is still there
        db.commit()

        assert db.query(models.UserSession).filter_by(user_id=alice.id).count() == 1
        assert victim.get("/api/me").status_code == 401
        assert auth.get_session_user_id(db, victim.cookies.get(auth.SESSION_COOKIE_NAME)) is None

    def test_blocking_twice_is_the_same_as_once(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        boss = signed_in(ADMIN)

        assert post(boss, f"/admin/users/{alice.id}/block").status_code == 200
        assert post(boss, f"/admin/users/{alice.id}/block").status_code == 200
        assert db.query(models.BlockedUser).count() == 1

    def test_unblocking_lets_the_account_log_in_again(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        boss = signed_in(ADMIN)
        post(boss, f"/admin/users/{alice.id}/block")

        assert post(boss, f"/admin/users/{alice.id}/unblock").json()["is_blocked"] is False
        assert login(TestClient(main.app), USER).status_code == 200

    def test_other_accounts_are_not_touched(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        make(db, OTHER)
        bystander = signed_in(OTHER)
        post(signed_in(ADMIN), f"/admin/users/{alice.id}/block")

        assert bystander.get("/api/me").status_code == 200

    @pytest.mark.parametrize("action", ["block", "unblock", "reset-password"])
    def test_you_cannot_act_on_yourself_or_on_another_administrator(self, api, db, action):
        boss = make(db, ADMIN)
        peer = make(db, OTHER_ADMIN)
        client = signed_in(ADMIN)

        assert post(client, f"/admin/users/{boss.id}/{action}").status_code == 400
        assert post(client, f"/admin/users/{peer.id}/{action}").status_code == 400
        assert db.query(models.BlockedUser).count() == 0

    @pytest.mark.parametrize("action", ["block", "unblock", "reset-password"])
    def test_an_unknown_account_is_a_404(self, api, db, action):
        make(db, ADMIN)

        assert post(signed_in(ADMIN), f"/admin/users/{uuid.uuid4()}/{action}").status_code == 404

    def test_a_blocked_account_cannot_open_the_chat_socket(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        victim = signed_in(USER)
        token = victim.cookies.get(auth.SESSION_COOKIE_NAME)

        assert auth.get_session_user_id(db, token) == alice.id  # the socket asks exactly this
        post(signed_in(ADMIN), f"/admin/users/{alice.id}/block")
        db.expire_all()

        assert auth.get_session_user_id(db, token) is None


class TestResetPassword:
    def test_it_gives_a_temporary_password_once_and_the_old_one_stops_working(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        victim = signed_in(USER)

        reply = post(signed_in(ADMIN), f"/admin/users/{alice.id}/reset-password")
        temporary = reply.json()["temporary_password"]

        assert reply.headers["cache-control"] == "no-store"
        assert len(temporary) == 14 and temporary.count("-") == 2
        assert set(temporary.replace("-", "")) <= set(admin.TEMPORARY_ALPHABET)
        assert victim.get("/api/me").status_code == 401
        assert login(TestClient(main.app), USER, PASSWORD).status_code == 401
        assert login(TestClient(main.app), USER, temporary).status_code == 200

    def test_a_reset_link_sent_before_it_is_worth_nothing(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        token = reset_tokens.issue(db, alice.id)
        post(signed_in(ADMIN), f"/admin/users/{alice.id}/reset-password")

        assert reset_tokens.find(db, token) is None

    def test_each_reset_gives_a_different_password(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        boss = signed_in(ADMIN)

        first = post(boss, f"/admin/users/{alice.id}/reset-password").json()["temporary_password"]
        second = post(boss, f"/admin/users/{alice.id}/reset-password").json()["temporary_password"]

        assert first != second

    def test_the_user_can_do_nothing_but_change_the_password_until_they_have(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        temporary = post(signed_in(ADMIN), f"/admin/users/{alice.id}/reset-password").json()["temporary_password"]

        client = TestClient(main.app)
        reply = login(client, USER, temporary)
        assert reply.json()["must_change_password"] is True

        assert client.get("/api/me").json()["must_change_password"] is True
        assert client.get("/api/conversations").status_code == 403
        assert client.get("/api/records").status_code == 403
        assert client.get("/api/journal").status_code == 403
        assert client.get("/api/me").status_code == 200

        done = client.post("/api/change-password", json={"current_password": temporary, "new_password": NEW},
                           headers={"Origin": ORIGIN})
        assert done.status_code == 200
        assert client.get("/api/me").json()["must_change_password"] is False
        assert client.get("/api/conversations").status_code == 200
        assert db.query(models.PasswordReset).count() == 0

    def test_a_locked_out_user_can_use_the_temporary_password_at_once(self, api, db):
        make(db, ADMIN)
        alice = make(db, USER)
        for _ in range(rate_limit.login_account_limiter.max_events):
            rate_limit.login_account_limiter.record(USER)
        assert login(TestClient(main.app), USER).status_code == 429

        temporary = post(signed_in(ADMIN), f"/admin/users/{alice.id}/reset-password").json()["temporary_password"]

        assert login(TestClient(main.app), USER, temporary).status_code == 200


class TestLogsHoldNoSecrets:
    def test_actions_are_logged_with_ids_only(self, api, db, caplog):
        make(db, ADMIN, "Boss Person")
        alice = make(db, USER, "Alice Person")
        boss = signed_in(ADMIN)

        with caplog.at_level(logging.INFO):
            post(boss, f"/admin/users/{alice.id}/block")
            post(boss, f"/admin/users/{alice.id}/unblock")
            temporary = post(boss, f"/admin/users/{alice.id}/reset-password").json()["temporary_password"]

        shown = caplog.text
        assert shown.count("Admin action:") == 3
        for secret in (temporary, USER, ADMIN, "Alice Person", "Boss Person", PASSWORD):
            assert secret not in shown
        assert alice.id in shown
