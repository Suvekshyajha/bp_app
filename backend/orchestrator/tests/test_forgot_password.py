"""Forgot password: a one-time link by e-mail, the same answer for every address, and a new password."""

import logging
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import auth
import mailer
import main
import models
import rate_limit
import reset_tokens
import routes
from database import get_db

KNOWN = "alice@example.com"
UNKNOWN = "nobody@example.com"
OLD = "correct-horse-battery"
NEW = "a-brand-new-passphrase-7"
ORIGIN = "http://localhost:5173"


@pytest.fixture(autouse=True)
def plain_cookies(monkeypatch):
    monkeypatch.setattr(auth, "COOKIE_SECURE", False)
    monkeypatch.setattr(auth, "COOKIE_SAMESITE", "lax")
    monkeypatch.setenv("APP_URL", "https://app.example.test/")


@pytest.fixture(autouse=True)
def clean_limiters():
    for name in ("login_ip_limiter", "login_failure_limiter", "login_account_limiter", "api_ip_limiter",
                 "forgot_ip_limiter", "forgot_email_limiter", "reset_try_limiter", "signup_ip_limiter"):
        getattr(rate_limit, name)._events.clear()

    yield


@pytest.fixture
def sent(monkeypatch):
    """Every mail the app tried to send: (address, link, minutes)."""

    box = []
    monkeypatch.setattr(routes.mailer, "send_reset", lambda to, link, minutes: box.append((to, link, minutes)))
    return box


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


def make(db, email=KNOWN, password=OLD):
    user = models.User(id=str(uuid.uuid4()), username="alice", email=email, password_hash=auth.hash_password(password))
    db.add(user)
    db.commit()
    return user


def forgot(client, email=KNOWN):
    return client.post("/api/forgot-password", json={"email": email}, headers={"Origin": ORIGIN})


def reset(client, token, password=NEW):
    return client.post("/api/reset-password", json={"token": token, "new_password": password}, headers={"Origin": ORIGIN})


def login(client, password, email=KNOWN):
    return client.post("/api/login", json={"email": email, "password": password}, headers={"Origin": ORIGIN})


def token_of(link):
    assert "#token=" in link
    return link.split("#token=", 1)[1]


class TestAskingForALink:
    def test_the_answer_is_identical_for_a_known_and_an_unknown_address(self, api, db, sent):
        make(db)

        known, unknown = forgot(api, KNOWN), forgot(api, UNKNOWN)

        assert known.status_code == unknown.status_code == 200
        assert known.json() == unknown.json() == {"message": routes.FORGOT_MESSAGE}
        assert known.headers["cache-control"] == "no-store"

    def test_only_a_known_address_gets_a_mail(self, api, db, sent):
        make(db)

        forgot(api, UNKNOWN)
        assert sent == []

        forgot(api, "  ALICE@Example.com ".strip())
        assert [item[0] for item in sent] == [KNOWN]

    def test_the_link_holds_the_secret_after_a_hash_so_no_server_ever_sees_it(self, api, db, sent):
        make(db)
        forgot(api)

        _, link, minutes = sent[0]

        assert link.startswith("https://app.example.test/reset-password#token=")  # APP_URL, no double slash
        assert "?" not in link
        assert len(token_of(link)) >= 40
        assert minutes == reset_tokens.valid_minutes() == 30

    def test_the_database_keeps_only_a_hash_of_the_secret(self, api, db, sent):
        user = make(db)
        forgot(api)
        token = token_of(sent[0][1])

        row = db.query(models.PasswordResetToken).one()
        assert row.user_id == user.id
        assert row.token_hash != token and token not in row.token_hash
        assert row.token_hash == reset_tokens.hash_token(token)

    def test_a_blocked_account_gets_no_mail_and_the_same_answer(self, api, db, sent):
        user = make(db)
        db.add(models.BlockedUser(user_id=user.id))
        db.commit()

        reply = forgot(api)

        assert reply.json() == {"message": routes.FORGOT_MESSAGE}
        assert sent == []
        assert db.query(models.PasswordResetToken).count() == 0

    def test_a_new_request_cancels_the_earlier_link(self, api, db, sent):
        make(db)
        forgot(api)
        forgot(api)
        first, second = (token_of(item[1]) for item in sent)

        assert reset(api, first).status_code == 400
        assert reset(api, second).status_code == 200

    def test_only_a_few_mails_an_hour_for_one_address_and_the_answer_does_not_change(self, api, db, sent):
        make(db)

        answers = []
        for _ in range(rate_limit.FORGOT_EMAIL_LIMIT + 3):
            rate_limit.forgot_ip_limiter._events.clear()  # only the per-address limit is under test here
            answers.append(forgot(api).json())

        assert len({str(a) for a in answers}) == 1
        assert len(sent) == rate_limit.FORGOT_EMAIL_LIMIT

    def test_one_network_cannot_ask_without_end(self, api, db, sent):
        for index in range(rate_limit.FORGOT_IP_LIMIT):
            assert forgot(api, f"user{index}@example.com").status_code == 200

        refused = forgot(api, "another@example.com")
        assert refused.status_code == 429
        assert "retry-after" in {key.lower() for key in refused.headers}

    def test_a_badly_formed_address_is_refused(self, api):
        assert forgot(api, "not-an-address").status_code == 422


class TestChoosingTheNewPassword:
    def test_it_changes_the_password_and_the_old_one_stops_working(self, api, db, sent):
        make(db)
        forgot(api)

        done = reset(api, token_of(sent[0][1]))

        assert done.status_code == 200
        assert done.headers["cache-control"] == "no-store"
        assert login(TestClient(main.app), OLD).status_code == 401
        assert login(TestClient(main.app), NEW).status_code == 200

    def test_it_does_not_log_you_in(self, api, db, sent):
        make(db)
        forgot(api)

        done = reset(api, token_of(sent[0][1]))

        assert auth.SESSION_COOKIE_NAME not in done.cookies
        assert api.get("/api/me").status_code == 401

    def test_every_open_session_ends(self, api, db, sent):
        make(db)
        other = TestClient(main.app)
        assert login(other, OLD).status_code == 200
        forgot(api)

        reset(api, token_of(sent[0][1]))

        assert other.get("/api/me").status_code == 401
        assert db.query(models.UserSession).count() == 0

    def test_a_link_works_once(self, api, db, sent):
        make(db)
        forgot(api)
        token = token_of(sent[0][1])

        assert reset(api, token).status_code == 200
        again = reset(api, token, "another-good-passphrase-9")

        assert again.status_code == 400
        assert again.json()["detail"] == routes.BAD_LINK
        assert login(TestClient(main.app), NEW).status_code == 200

    def test_an_expired_link_and_a_made_up_one_get_the_same_refusal(self, api, db, sent):
        make(db)
        forgot(api)
        token = token_of(sent[0][1])
        row = db.query(models.PasswordResetToken).one()
        row.expires_at = auth._now() - timedelta(seconds=1)
        db.commit()

        expired = reset(api, token)
        invented = reset(api, "x" * 43)

        assert expired.status_code == invented.status_code == 400
        assert expired.json() == invented.json() == {"detail": routes.BAD_LINK}

    def test_a_weak_password_is_refused_and_the_link_is_kept_for_another_try(self, api, db, sent):
        make(db)
        forgot(api)
        token = token_of(sent[0][1])

        assert reset(api, token, "password").status_code == 400
        assert reset(api, token, "12345678").status_code == 400
        assert reset(api, token, "short").status_code == 422
        assert reset(api, token, NEW).status_code == 200

    def test_a_blocked_account_cannot_use_a_link_it_was_sent_before(self, api, db, sent):
        user = make(db)
        forgot(api)
        db.add(models.BlockedUser(user_id=user.id))
        db.commit()

        refused = reset(api, token_of(sent[0][1]))

        assert refused.status_code == 400
        assert login(TestClient(main.app), OLD).status_code == 403  # the password is unchanged

    def test_it_ends_an_administrators_reset_too(self, api, db, sent):
        user = make(db)
        db.add(models.PasswordReset(user_id=user.id))
        db.commit()
        forgot(api)

        reset(api, token_of(sent[0][1]))

        assert db.query(models.PasswordReset).count() == 0

    def test_it_lets_a_locked_out_user_in_at_once(self, api, db, sent):
        make(db)
        for _ in range(rate_limit.login_account_limiter.max_events):
            rate_limit.login_account_limiter.record(KNOWN)
        forgot(api)

        reset(api, token_of(sent[0][1]))

        assert login(TestClient(main.app), NEW).status_code == 200

    def test_guessing_links_is_limited_per_network(self, api, db):
        for _ in range(rate_limit.RESET_TRY_LIMIT):
            assert reset(api, "y" * 43).status_code == 400

        assert reset(api, "y" * 43).status_code == 429

    def test_another_account_is_not_touched(self, api, db, sent):
        make(db)
        bob = make(db, "bob@example.com", "bobs-own-passphrase-1")
        forgot(api)

        reset(api, token_of(sent[0][1]))

        assert login(TestClient(main.app), "bobs-own-passphrase-1", "bob@example.com").status_code == 200
        assert db.get(models.User, bob.id) is not None


class TestNothingSecretIsLogged:
    def test_no_address_secret_or_password_reaches_the_logs(self, api, db, sent, caplog):
        make(db)

        with caplog.at_level(logging.INFO):
            forgot(api)
            forgot(api, UNKNOWN)
            token = token_of(sent[0][1])
            reset(api, "z" * 43)
            reset(api, token, "12345678")
            reset(api, token, NEW)

        shown = caplog.text
        for secret in (token, NEW, "12345678", KNOWN, UNKNOWN, "alice@"):
            assert secret not in shown
        assert "Password reset requested: user=" in shown
        assert "Password reset by link: user=" in shown


class TestTheMailer:
    @pytest.fixture
    def smtp(self, monkeypatch):
        calls = []

        class Fake:
            def __init__(self, host, port, timeout=None, context=None):
                self.kind = type(self).__name__
                calls.append((self.kind, host, port, timeout))

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def starttls(self, context=None):
                assert context is not None  # certificates are checked
                calls.append("starttls")

            def login(self, user, password):
                calls.append(("login", user, password))

            def send_message(self, message):
                calls.append(("send", message["To"], message["Subject"], message.get_content()))

        class FakeSSL(Fake):
            pass

        monkeypatch.setattr(mailer.smtplib, "SMTP", Fake)
        monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSSL)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
        monkeypatch.setenv("SMTP_USER", "sender@example.test")
        monkeypatch.setenv("SMTP_PASSWORD", "smtp-secret")
        monkeypatch.delenv("SMTP_FROM", raising=False)
        monkeypatch.delenv("SMTP_SECURITY", raising=False)
        monkeypatch.delenv("SMTP_PORT", raising=False)
        return calls

    LINK = "https://app.example.test/reset-password#token=abc"

    def test_it_encrypts_before_it_logs_in_and_then_sends(self, smtp):
        assert mailer.send_reset(KNOWN, self.LINK, 30) is True

        kinds = [item if isinstance(item, str) else item[0] for item in smtp]
        assert kinds == ["Fake", "starttls", "login", "send"]
        assert smtp[0][1:] == ("smtp.example.test", 587, mailer.SMTP_TIMEOUT_SECONDS)
        sent = smtp[-1]
        assert sent[1] == KNOWN and sent[2] == "Reset your InfoMate password"
        assert self.LINK in sent[3] and "30 minutes" in sent[3]

    def test_ssl_mode_uses_the_ssl_port_and_connection(self, smtp, monkeypatch):
        monkeypatch.setenv("SMTP_SECURITY", "ssl")

        mailer.send_reset(KNOWN, self.LINK, 30)

        assert smtp[0][:3] == ("FakeSSL", "smtp.example.test", 465)
        assert "starttls" not in smtp

    def test_the_sender_defaults_to_the_login_name_and_can_be_set(self, monkeypatch):
        monkeypatch.delenv("SMTP_FROM", raising=False)
        monkeypatch.delenv("SMTP_USER", raising=False)
        assert mailer.build_message(KNOWN, self.LINK, 30)["From"] == "no-reply@localhost"
        monkeypatch.setenv("SMTP_USER", "sender@example.test")
        assert mailer.build_message(KNOWN, self.LINK, 30)["From"] == "sender@example.test"
        monkeypatch.setenv("SMTP_FROM", "InfoMate <hello@example.test>")
        assert mailer.build_message(KNOWN, self.LINK, 30)["From"] == "InfoMate <hello@example.test>"

    def test_an_address_cannot_inject_a_header(self):
        with pytest.raises(ValueError):
            mailer.build_message("a@example.test\nBcc: victim@example.test", self.LINK, 30)

    def test_a_failing_server_gives_false_and_logs_only_the_kind_of_error(self, smtp, monkeypatch, caplog):
        def boom(self, message):
            raise ConnectionRefusedError(f"cannot reach for {KNOWN} using smtp-secret")

        monkeypatch.setattr(mailer.smtplib.SMTP, "send_message", boom)

        with caplog.at_level(logging.INFO):
            assert mailer.send_reset(KNOWN, self.LINK, 30) is False

        assert "ConnectionRefusedError" in caplog.text
        for secret in (KNOWN, "smtp-secret", "abc"):
            assert secret not in caplog.text

    def test_a_send_is_counted_as_an_outside_call(self, smtp):
        from common import resilience

        resilience.reset()
        mailer.send_reset(KNOWN, self.LINK, 30)

        assert "email" in {provider for provider in resilience._providers}

    def test_with_no_server_in_development_the_link_is_printed_for_testing(self, monkeypatch, caplog):
        monkeypatch.delenv("SMTP_HOST", raising=False)
        monkeypatch.delenv("APP_ENV", raising=False)

        with caplog.at_level(logging.INFO):
            assert mailer.send_reset(KNOWN, self.LINK, 30) is False

        assert self.LINK in caplog.text
        assert KNOWN not in caplog.text

    def test_with_no_server_in_production_nothing_secret_is_printed(self, monkeypatch, caplog):
        monkeypatch.delenv("SMTP_HOST", raising=False)
        monkeypatch.setenv("APP_ENV", "production")

        with caplog.at_level(logging.INFO):
            assert mailer.send_reset(KNOWN, self.LINK, 30) is False

        assert "SMTP_HOST is not set" in caplog.text
        assert "abc" not in caplog.text and KNOWN not in caplog.text
