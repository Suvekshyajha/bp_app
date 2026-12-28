"""Confirming the e-mail address of a new account: the link, the limits, and what waits until it is opened."""

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import auth
import email_checks
import mailer
import main
import models
import rate_limit
import reset_tokens
import websocket
from database import get_db

EMAIL = "new@example.com"
PASSWORD = "correct-horse-battery"
CHAT = "11111111-1111-4111-8111-111111111111"
ORIGIN = {"Origin": "http://localhost:5173"}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(auth, "COOKIE_SECURE", False)
    monkeypatch.setattr(auth, "COOKIE_SAMESITE", "lax")
    monkeypatch.setenv("APP_URL", "https://app.example.test/")
    monkeypatch.setenv("EMAIL_VERIFICATION", "true")

    for limiter in vars(rate_limit).values():
        if isinstance(limiter, rate_limit.SlidingWindowRateLimiter):
            limiter._events.clear()


@pytest.fixture
def sent(monkeypatch):
    box = []
    monkeypatch.setattr(mailer, "send_verification", lambda to, link, hours: box.append((to, link, hours)))
    return box


@pytest.fixture
def api(session_factory, monkeypatch):
    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    main.app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(websocket, "SessionLocal", session_factory)
    yield TestClient(main.app, headers=ORIGIN)
    main.app.dependency_overrides.pop(get_db, None)


def sign_up(api, email=EMAIL):
    return api.post("/api/signup", json={"username": "New", "email": email, "password": PASSWORD})


def token_of(mail):
    return mail[1].split("#token=", 1)[1]


def verify(api, token):
    return api.post("/api/verify-email", json={"token": token})


def test_a_new_account_gets_a_link_and_is_confirmed_by_it_once(api, db, sent):
    answer = sign_up(api)

    assert answer.status_code == 200 and answer.json()["email_unverified"] is True
    assert sent[0][0] == EMAIL and sent[0][2] == 24
    assert sent[0][1].startswith("https://app.example.test/verify-email#token=")
    assert api.get("/api/me").json()["email_unverified"] is True

    token = token_of(sent[0])
    assert token not in db.query(models.EmailCheck).one().token_hash  # only its hash is kept

    first = verify(api, token)
    assert first.status_code == 200 and first.headers["cache-control"] == "no-store"
    assert api.get("/api/me").json()["email_unverified"] is False
    assert verify(api, token).status_code == 400


def test_opening_the_link_without_the_button_changes_nothing(api, sent):
    sign_up(api)

    assert api.get("/api/verify-email", params={"token": token_of(sent[0])}).status_code == 405
    assert api.get("/api/me").json()["email_unverified"] is True


def test_an_expired_link_does_not_confirm_and_the_account_stays_unconfirmed(api, db, sent):
    sign_up(api)
    db.query(models.EmailCheck).update({"expires_at": auth._now() - timedelta(minutes=1)})
    db.commit()

    assert verify(api, token_of(sent[0])).status_code == 400
    assert api.get("/api/me").json()["email_unverified"] is True


def test_a_link_confirms_only_the_account_it_was_made_for(api, sent):
    sign_up(api, "first@example.com")
    sign_up(api, "second@example.com")  # now signed in as the second

    assert verify(api, token_of(sent[0])).status_code == 200
    assert api.get("/api/me").json()["email_unverified"] is True


def test_a_new_link_replaces_the_old_one_and_is_limited(api, sent):
    sign_up(api)

    assert api.post("/api/verify-email/resend").status_code == 200
    assert verify(api, token_of(sent[0])).status_code == 400
    assert verify(api, token_of(sent[1])).status_code == 200

    # Confirmed: nothing more is sent
    assert api.post("/api/verify-email/resend").status_code == 200
    assert len(sent) == 2


def test_asking_again_and_again_is_refused(api, sent):
    sign_up(api)
    codes = [api.post("/api/verify-email/resend").status_code for _ in range(4)]

    assert codes == [200, 200, 200, 429]


def test_a_new_link_needs_a_login(api, sent):
    assert api.post("/api/verify-email/resend").status_code == 401


def test_guessing_links_is_limited_per_address(api):
    codes = [verify(api, "x" * 40).status_code for _ in range(11)]

    assert codes[:10] == [400] * 10 and codes[10] == 429


def test_an_account_from_before_is_not_locked_out(api, db):
    user = models.User(id=str(uuid.uuid4()), username="old", email="old@example.com", password_hash=auth.hash_password(PASSWORD))
    db.add(user)
    db.commit()

    answer = api.post("/api/login", json={"email": "old@example.com", "password": PASSWORD})
    assert answer.json()["email_unverified"] is False


def test_with_the_setting_off_nothing_changes(api, db, sent, monkeypatch):
    monkeypatch.setenv("EMAIL_VERIFICATION", "false")

    assert sign_up(api).json()["email_unverified"] is False
    assert sent == [] and db.query(models.EmailCheck).count() == 0


def test_a_password_reset_by_mail_proves_the_address_too(api, db, sent):
    user_id = sign_up(api).json()["user_id"]
    token = reset_tokens.issue(db, user_id)

    answer = api.post("/api/reset-password", json={"token": token, "new_password": "another-long-passphrase"})
    assert answer.status_code == 200
    assert db.query(models.EmailCheck).count() == 0


# Everything that costs the app a call to an AI provider
GATED = {
    ("POST", "/api/documents"), ("POST", "/api/study/ask"), ("POST", "/api/study/generate"), ("POST", "/api/study/quiz"), ("POST", "/api/study/quiz/mark"),
    ("POST", "/api/study/guide"), ("POST", "/api/journal/summary"), ("GET", "/api/records/types"),
    ("PUT", "/api/journal/11111111-1111-4111-8111-111111111111"), ("POST", "/api/facts"), ("PUT", "/api/facts/11111111-1111-4111-8111-111111111111"),
    ("POST", "/api/memories/search"), ("POST", "/api/conversations/{conversation_id}/continue"),
}


@pytest.mark.parametrize("method, path", sorted(GATED))
def test_nothing_that_asks_the_model_works_before(api, sent, method, path):
    sign_up(api)
    answer = api.request(method, path.replace("{conversation_id}", "a-chat"), json={})

    assert answer.status_code == 403
    assert answer.json()["detail"] == email_checks.VERIFY_FIRST


def test_reading_still_works_before(api, sent):
    sign_up(api)
    assert api.get("/api/conversations").status_code == 200


def test_a_question_in_the_chat_is_answered_with_the_reason_and_the_chat_stays_open(api, sent, fake_service):
    sign_up(api)

    with api.websocket_connect("/ws/chat", headers=ORIGIN) as socket:
        socket.send_json({"query": "hello", "conversation_id": CHAT})
        assert socket.receive_json() == {"error": email_checks.VERIFY_FIRST, "conversation_id": CHAT}
        assert fake_service.calls == []

        verify(api, token_of(sent[0]))
        socket.send_json({"query": "hello", "conversation_id": CHAT})
        assert "error" not in socket.receive_json()


@pytest.mark.parametrize("setting, host, env, starts", [
    ("true", "", "production", False), ("true", "smtp.example.test", "production", True),
    ("true", "", "development", True), ("false", "", "production", True),
])
def test_production_does_not_start_without_a_way_to_confirm(monkeypatch, setting, host, env, starts):
    monkeypatch.setenv("EMAIL_VERIFICATION", setting)
    monkeypatch.setenv("SMTP_HOST", host)
    monkeypatch.setenv("APP_ENV", env)

    if starts:
        email_checks.require_mail_server()
    else:
        with pytest.raises(RuntimeError, match="SMTP_HOST"):
            email_checks.require_mail_server()


def test_the_mail_says_what_it_is_and_the_link_is_only_logged_in_development(monkeypatch, caplog):
    message = mailer.build_verification(EMAIL, "https://app/verify-email#token=SECRET", 24)
    assert message["To"] == EMAIL and "SECRET" in message.get_content()

    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("APP_ENV", "production")

    with caplog.at_level("DEBUG"):
        mailer.send_verification(EMAIL, "https://app/verify-email#token=SECRET", 24)

    assert "SECRET" not in caplog.text and EMAIL not in caplog.text




def test_a_new_link_asked_for_while_confirming_does_not_undo_it(api, db, sent, monkeypatch):
    user_id = sign_up(api).json()["user_id"]
    real = email_checks.pending

    def confirmed_right_after(session, wanted):
        answer = real(session, wanted)
        db.query(models.EmailCheck).filter(models.EmailCheck.user_id == user_id).delete()
        db.commit()
        return answer

    monkeypatch.setattr(email_checks, "pending", confirmed_right_after)
    assert api.post("/api/verify-email/resend").status_code == 200
    monkeypatch.setattr(email_checks, "pending", real)

    assert len(sent) == 1
    assert api.get("/api/me").json()["email_unverified"] is False


def test_no_account_is_made_when_the_check_cannot_be_stored(api, db, sent, monkeypatch):
    """Else it would count as confirmed: only a row says that an address still has to be."""

    from sqlalchemy.exc import OperationalError

    def fail(**_):
        raise OperationalError("INSERT", {}, Exception("x"))

    monkeypatch.setattr(email_checks, "EmailCheck", fail)

    with pytest.raises(OperationalError):
        sign_up(api)

    assert db.query(models.User).count() == 0
