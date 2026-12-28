"""The signed-in devices and the security history of an account, and the mails about them."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import auth
import devices
import email_checks
import mailer
import main
import models
import rate_limit
import reset_tokens
import security_log
from database import get_db

PASSWORD = "correct-horse-battery"
NEW = "a-brand-new-passphrase-7"
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(auth, "COOKIE_SECURE", False)
    monkeypatch.setattr(auth, "COOKIE_SAMESITE", "lax")

    for limiter in vars(rate_limit).values():
        if isinstance(limiter, rate_limit.SlidingWindowRateLimiter):
            limiter._events.clear()


@pytest.fixture
def mails(monkeypatch):
    box = []
    monkeypatch.setattr(mailer, "send_notice", lambda to, kind, device, when: box.append((to, kind, device)))
    return box


@pytest.fixture
def browser(session_factory):
    """Makes a browser of its own: separate cookies, its own User-Agent."""

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    main.app.dependency_overrides[get_db] = override_get_db
    yield lambda agent=CHROME: TestClient(main.app, headers={"Origin": "http://localhost:5173", "User-Agent": agent})
    main.app.dependency_overrides.pop(get_db, None)


def sign_up(client, name="asha"):
    answer = client.post("/api/signup", json={"username": name, "email": f"{name}@example.com", "password": PASSWORD})
    assert answer.status_code == 200
    return answer.json()["user_id"]


def log_in(client, name="asha", password=PASSWORD):
    return client.post("/api/login", json={"email": f"{name}@example.com", "password": password})


def listed(client):
    return client.get("/api/account/devices").json()["devices"]


def history(client):
    return [event["kind"] for event in client.get("/api/account/security-events").json()["events"]]


@pytest.mark.parametrize("agent, expected", [
    (CHROME, "Chrome on Windows"),
    (CHROME + " Edg/140.0", "Edge on Windows"),
    (IPHONE, "Safari on iPhone"),
    ("Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Mobile Safari/537.36", "Chrome on Android"),
    ("Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0", "Firefox on Linux"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.0 Safari/605.1.15", "Safari on Mac"),
    ("curl/8.0", "Unknown device"), ("", "Unknown device"),
    ("<script>alert(1)</script> visit https://evil.example", "Unknown device"),
])
def test_a_device_is_named_with_the_apps_own_words_only(agent, expected):
    assert devices.words(agent) == expected


def test_the_list_shows_every_device_marks_this_one_and_holds_no_session_id(browser, db, mails):
    laptop, phone = browser(), browser(IPHONE)
    sign_up(laptop)
    log_in(phone)

    found = listed(laptop)
    assert sorted((one["device"], one["current"]) for one in found) == [("Chrome on Windows", True), ("Safari on iPhone", False)]

    text = laptop.get("/api/account/devices").text
    for session in db.query(models.UserSession).all():
        assert session.id not in text
    for client in (laptop, phone):
        assert client.cookies[auth.SESSION_COOKIE_NAME] not in text


def test_one_device_is_logged_out_and_the_others_stay(browser, mails):
    laptop, phone = browser(), browser(IPHONE)
    sign_up(laptop)
    log_in(phone)
    target = next(one["id"] for one in listed(laptop) if not one["current"])

    assert laptop.delete(f"/api/account/devices/{target}").status_code == 204
    assert phone.get("/api/me").status_code == 401
    assert laptop.get("/api/me").status_code == 200
    assert history(laptop)[0] == "device_signed_out"
    assert laptop.delete(f"/api/account/devices/{target}").status_code == 404


def test_all_others_are_logged_out_at_once(browser, mails):
    laptop, phone, tablet = browser(), browser(IPHONE), browser()
    sign_up(laptop)
    log_in(phone)
    log_in(tablet)

    assert laptop.post("/api/account/devices/end-others").json() == {"ended": 2}
    assert [one["current"] for one in listed(laptop)] == [True]
    assert phone.get("/api/me").status_code == tablet.get("/api/me").status_code == 401
    assert laptop.post("/api/account/devices/end-others").json() == {"ended": 0}
    assert history(laptop).count("others_signed_out") == 1


def test_another_users_device_and_history_are_out_of_reach(browser, mails):
    asha, ben = browser(), browser()
    sign_up(asha)
    sign_up(ben, "ben")
    hers = listed(asha)[0]["id"]

    assert ben.delete(f"/api/account/devices/{hers}").status_code == 404
    assert ben.post("/api/account/devices/end-others").json() == {"ended": 0}
    assert asha.get("/api/me").status_code == 200
    asha.post("/api/change-password", json={"current_password": PASSWORD, "new_password": NEW})
    assert history(ben) == []


def test_everything_needs_a_login(browser):
    client = browser()

    for method, path in (("GET", "devices"), ("DELETE", "devices/x"), ("POST", "devices/end-others"), ("GET", "security-events")):
        assert client.request(method, f"/api/account/{path}").status_code == 401


def test_an_ended_or_expired_session_is_not_listed(browser, db, mails):
    laptop, phone = browser(), browser(IPHONE)
    sign_up(laptop)
    log_in(phone)
    phone.post("/api/logout")
    assert len(listed(laptop)) == 1

    log_in(phone)
    db.query(models.UserSession).filter(models.UserSession.id == auth._hash_token(phone.cookies[auth.SESSION_COOKIE_NAME])).update(
        {"expires_at": auth._now() - timedelta(minutes=1)})
    db.commit()
    assert len(listed(laptop)) == 1


def test_details_of_ended_sessions_do_not_pile_up(browser, db, mails):
    laptop = browser()
    sign_up(laptop)
    for _ in range(5):
        laptop.post("/api/logout")
        log_in(laptop)

    assert db.query(models.SessionDetail).count() == 1


def test_a_session_from_before_the_update_can_be_ended_too(browser, db, mails):
    laptop = browser()
    user_id = sign_up(laptop)
    db.add(models.UserSession(id="old-session", user_id=user_id, expires_at=auth._now() + timedelta(minutes=5)))
    db.commit()

    old = next(one for one in listed(laptop) if not one["current"])
    assert old["device"] == "Unknown device"
    assert laptop.delete(f"/api/account/devices/{old['id']}").status_code == 204
    assert len(listed(laptop)) == 1


def test_a_new_device_is_mailed_once_and_the_first_one_never(browser, db, mails):
    laptop, phone = browser(), browser(IPHONE)
    sign_up(laptop)
    laptop.post("/api/logout")
    log_in(laptop)
    assert mails == []

    log_in(phone)
    phone.post("/api/logout")
    log_in(phone)
    assert mails == [("asha@example.com", "new_device", "Safari on iPhone")]
    assert history(laptop) == ["new_device"]

    kept = {row.device_hash for row in db.query(models.KnownDevice).all()}
    assert len(kept) == 2 and phone.cookies[devices.COOKIE_NAME] not in kept  # only hashes


def test_the_same_kind_of_browser_elsewhere_is_still_a_new_device(browser, mails):
    sign_up(browser())
    log_in(browser())
    assert [kind for _, kind, _ in mails] == ["new_device"]


def test_a_wrong_password_from_a_new_device_mails_nobody(browser, mails):
    sign_up(browser())
    assert log_in(browser(IPHONE), password="wrong").status_code == 401
    assert mails == []


def test_a_made_up_device_cookie_is_replaced(browser, mails):
    sign_up(browser())
    odd = browser(IPHONE)
    odd.cookies.set(devices.COOKIE_NAME, "x")
    log_in(odd)

    assert [kind for _, kind, _ in mails] == ["new_device"]
    assert max(len(cookie.value) for cookie in odd.cookies.jar if cookie.name == devices.COOKIE_NAME) >= 40


def test_a_changed_password_is_in_the_history_and_mailed(browser, db, mails):
    laptop = browser()
    user_id = sign_up(laptop)
    laptop.post("/api/change-password", json={"current_password": PASSWORD, "new_password": NEW})
    token = reset_tokens.issue(db, user_id)
    laptop.post("/api/reset-password", json={"token": token, "new_password": "another-fine-phrase-3"})
    log_in(laptop, password="another-fine-phrase-3")

    assert [kind for _, kind, _ in mails] == ["password_changed", "password_reset"]
    assert history(laptop) == ["password_reset", "password_changed"]


def test_no_mail_goes_to_an_address_nobody_confirmed(browser, mails, monkeypatch):
    monkeypatch.setenv("EMAIL_VERIFICATION", "true")
    monkeypatch.setattr(mailer, "send_verification", lambda *_: None)
    laptop = browser()
    sign_up(laptop)
    log_in(browser(IPHONE))

    assert mails == [] and history(laptop) == ["new_device"]


def test_the_history_keeps_fifty_and_ninety_days(browser, db):
    laptop = browser()
    user_id = sign_up(laptop)
    db.add(models.SecurityEvent(id="old", user_id=user_id, kind="new_device", device="", at=auth._now() - timedelta(days=91)))
    db.commit()

    for _ in range(55):
        security_log.record(db, user_id, "password_changed", "Chrome on Windows")

    assert db.query(models.SecurityEvent).count() == 50
    assert history(laptop) == ["password_changed"] * 50


def test_an_unknown_kind_is_a_mistake_in_the_code(db, user):
    with pytest.raises(ValueError):
        security_log.record(db, user.id, "something", "")


@pytest.mark.parametrize("kind", sorted(mailer.NOTICES))
def test_a_mail_holds_no_link(kind, monkeypatch):
    monkeypatch.setenv("APP_URL", "https://app.example.test")
    message = mailer.build_notice("asha@example.com", kind, "Safari on iPhone", "28 December 2026, 10:00 UTC")
    text = message.get_content()

    assert "://" not in text and "www." not in text and "app.example.test" not in text
    assert "Safari on iPhone" in text


def test_a_cross_site_device_cookie_is_partitioned_like_the_session(browser, monkeypatch, mails):
    monkeypatch.setattr(auth, "COOKIE_SECURE", True)
    monkeypatch.setattr(auth, "COOKIE_SAMESITE", "none")
    answer = browser().post("/api/signup", json={"username": "asha", "email": "asha@example.com", "password": PASSWORD})
    cookies = answer.headers.get_list("set-cookie")

    assert len(cookies) == 2
    assert all("Partitioned" in one and "HttpOnly" in one and "Secure" in one for one in cookies)


def test_confirming_the_address_is_in_the_history(browser, db, monkeypatch):
    monkeypatch.setenv("EMAIL_VERIFICATION", "true")
    links = []
    monkeypatch.setattr(mailer, "send_verification", lambda to, link, hours: links.append(link))
    laptop = browser()
    sign_up(laptop)
    laptop.post("/api/verify-email", json={"token": links[0].split("#token=")[1]})

    assert history(laptop) == ["email_confirmed"]
    assert email_checks.enabled()


# ---------- When the bookkeeping fails ----------

@pytest.fixture
def broken_log(monkeypatch):
    """The database refuses every write of the security history and of the known devices."""

    from sqlalchemy.exc import OperationalError

    def fail(*_, **__):
        raise OperationalError("INSERT", {}, Exception("database is locked"))

    monkeypatch.setattr(security_log, "SecurityEvent", fail)
    monkeypatch.setattr(devices, "KnownDevice", fail)


def test_a_failed_history_never_undoes_what_the_user_did(browser, mails, monkeypatch, request):
    laptop = browser()
    sign_up(laptop)
    request.getfixturevalue("broken_log")

    assert log_in(browser(IPHONE)).status_code == 200
    answer = laptop.post("/api/change-password", json={"current_password": PASSWORD, "new_password": NEW})
    assert answer.status_code == 200
    assert laptop.get("/api/me").status_code == 200  # the new cookie arrived
    assert log_in(browser(), password=NEW).status_code == 200


def test_two_logins_at_once_from_one_new_browser_both_work(browser, session_factory, monkeypatch, mails):
    """The other login stores the device between this one's look and its write."""

    shared = browser()
    sign_up(shared, "ben")
    user_id = sign_up(browser())
    value = shared.cookies[devices.COOKIE_NAME]
    real = auth._hash_token

    def racing(token):
        if token == value and not raced:
            raced.append(True)
            with session_factory() as other:
                other.add(models.KnownDevice(user_id=user_id, device_hash=real(value), last_login=auth._now()))
                other.commit()
        return real(token)

    raced = []
    monkeypatch.setattr(auth, "_hash_token", racing)
    assert log_in(shared).status_code == 200
    assert shared.get("/api/me").json()["user_id"] == user_id


def test_the_first_login_to_an_older_account_is_reported(browser, db, mails):
    first = browser()
    sign_up(first)
    db.query(models.KnownDevice).delete()  # as for an account from before devices were remembered
    db.commit()

    log_in(browser(IPHONE))
    assert [kind for _, kind, _ in mails] == ["new_device"]


def test_a_signed_in_request_holds_no_write_lock(db, user, engine):
    """SQLite has one writer: a request that kept the lock would stop every login until it ended."""

    token = auth.create_session(db, user.id)
    auth.keep_session(db, token)  # nothing to extend yet

    assert db.in_transaction() is False


def test_a_session_that_ends_while_the_list_is_read_is_no_error(db, user, session_factory, monkeypatch):
    token = auth.create_session(db, user.id, "Chrome on Windows")
    auth.create_session(db, user.id, "Safari on iPhone")
    real = db.commit

    def commit():
        real()
        with session_factory() as other:
            other.query(models.UserSession).filter(models.UserSession.id != auth._hash_token(token)).delete()
            other.commit()

    monkeypatch.setattr(db, "commit", commit)
    assert len(devices.listed(db, user.id, token)) == 2
