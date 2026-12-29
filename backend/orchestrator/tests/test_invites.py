"""Personal invites: who makes them, what they open, and what stays unknown."""

from datetime import timedelta
from urllib.parse import parse_qs

import pytest

import account_delete
import auth
import invites
import models
import rate_limit
from test_admin import ADMIN, ORIGIN, OTHER_ADMIN, PASSWORD, USER, api, clean_limiters, db, make, plain_cookies  # noqa: F401

GUEST = "guest@example.com"


@pytest.fixture(autouse=True)
def invite_only(monkeypatch):
    monkeypatch.setenv("SIGNUP_INVITE_ONLY", "true")
    monkeypatch.setenv("SIGNUP_CODE", "")
    rate_limit.signup_try_limiter._events.clear()


@pytest.fixture
def boss(api, db):  # noqa: F811
    user = make(db, ADMIN)
    log_in(api, ADMIN)
    return user


def log_in(api, email):  # noqa: F811
    assert api.post("/api/login", headers={"Origin": ORIGIN}, json={"email": email, "password": PASSWORD}).status_code == 200


def invite(api, email=GUEST):  # noqa: F811
    answer = api.post("/api/admin/invites", headers={"Origin": ORIGIN}, json={"email": email})
    assert answer.status_code == 201, answer.text
    return parse_qs(answer.json()["link"].split("#")[1])["invite"][0]


def sign_up(api, code="", email=GUEST, password=PASSWORD):  # noqa: F811
    api.cookies.clear()
    return api.post("/api/signup", headers={"Origin": ORIGIN}, json={
        "username": "guest", "email": email, "password": password, "invite_code": code,
    })


def test_an_invite_opens_one_account_for_its_address(api, boss, db):  # noqa: F811
    code = invite(api, "Guest@Example.com")

    assert sign_up(api, code, "someone.else@example.com").json()["detail"] == "This invite is for another email address."
    assert sign_up(api, code, password="password123").status_code == 400  # does not use it up
    assert sign_up(api, code).status_code == 200
    assert db.query(models.Invite).count() == 0
    assert sign_up(api, code, "third@example.com").status_code == 403


def test_nobody_signs_up_without_one_and_known_addresses_stay_unknown(api, db):  # noqa: F811
    make(db, USER)

    assert api.get("/api/signup-options").json() == {"invite_required": True}
    for email in (GUEST, USER):
        assert sign_up(api, "", email).status_code == 403
        assert sign_up(api, "x" * 43, email).status_code == 403


def test_a_new_link_replaces_the_old_one_and_a_cancelled_or_old_one_is_refused(api, boss, db):  # noqa: F811
    first, second = invite(api), invite(api)
    listed = api.get("/api/admin/invites")
    assert [one["email"] for one in listed.json()["invites"]] == [GUEST]
    assert second not in listed.text and "link" not in listed.text and listed.headers["Cache-Control"] == "no-store"

    path = f"/api/admin/invites/{listed.json()['invites'][0]['id']}"
    assert api.delete(path, headers={"Origin": ORIGIN}).status_code == 204
    assert api.delete(path, headers={"Origin": ORIGIN}).status_code == 404

    third = invite(api)
    db.query(models.Invite).update({"expires_at": auth._now() - timedelta(minutes=1)})
    db.commit()
    assert api.get("/api/admin/invites").json() == {"invites": []}
    assert [sign_up(api, code).status_code for code in (first, second, third)] == [403] * 3


def test_only_an_administrator_makes_them_and_not_for_an_account_that_exists(api, boss, db):  # noqa: F811
    make(db, USER)
    assert api.post("/api/admin/invites", headers={"Origin": ORIGIN}, json={"email": USER}).status_code == 409

    log_in(api, USER)
    assert api.get("/api/admin/invites").status_code == 404
    assert api.post("/api/admin/invites", headers={"Origin": ORIGIN}, json={"email": GUEST}).status_code == 404


def test_the_secret_is_only_in_the_link(api, boss, db, caplog):  # noqa: F811
    code = invite(api)
    row = db.query(models.Invite).one()

    assert code not in (row.id, row.token_hash) and code not in caplog.text and GUEST not in caplog.text


def test_the_shared_code_still_works_when_it_is_set(api, boss, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SIGNUP_CODE", "the-code")
    code = invite(api)

    assert sign_up(api, "the-code", "friend@example.com").status_code == 200
    assert sign_up(api, code).status_code == 200


def test_two_people_cannot_use_one_invite(api, boss, db, monkeypatch):  # noqa: F811
    code = invite(api)
    monkeypatch.setattr(invites, "spend", lambda db, invite_id: False)  # the other one was faster

    assert sign_up(api, code).status_code == 403
    assert db.query(models.User).filter_by(email=GUEST).count() == 0


def test_the_invites_of_a_deleted_administrator_go_too(api, boss, db):  # noqa: F811
    make(db, OTHER_ADMIN)
    invite(api)
    account_delete.begin(db, boss)

    assert db.query(models.Invite).count() == 0
