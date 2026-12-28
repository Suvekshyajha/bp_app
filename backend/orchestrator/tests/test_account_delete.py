"""POST /api/account/delete: nothing is left of the user, nobody else loses anything, and a failure is finished later."""

import asyncio
import logging
from datetime import datetime, timedelta

import grpc
import pytest
from sqlalchemy import DateTime

import account_delete
import auth
import chat_client
import ingest_client
import mailer
import models
import rate_limit
import records_client
import tickets
import websocket
from auth import hash_password
from conftest import ChatServiceError
from database import Base
from test_change_password import ORIGIN, api, plain_cookies  # noqa: F401  (fixtures)

PASSWORD = "correct-horse-battery"
EMAIL = "alice@example.com"


@pytest.fixture(autouse=True)
def clean(monkeypatch, session_factory):
    for limiter in (rate_limit.password_change_limiter, rate_limit.api_ip_limiter, rate_limit.login_ip_limiter,
                    rate_limit.login_failure_limiter, rate_limit.login_account_limiter):
        limiter._events.clear()
    monkeypatch.setattr(account_delete, "SessionLocal", session_factory)


@pytest.fixture
def services(monkeypatch):
    """The three services; `down` names those that fail."""

    class Services:
        erased, down = [], set()

    calls = Services()
    calls.erased, calls.down = [], set()

    async def erase(name, user_id):
        if name in calls.down:
            raise ChatServiceError(grpc.StatusCode.UNAVAILABLE, "down")
        calls.erased.append((name, user_id))

    async def ask(method, message, user_id):
        assert method == "EraseUser"
        await erase("records", user_id)

    monkeypatch.setattr(ingest_client, "erase_user", lambda user: erase("documents", user), raising=False)
    monkeypatch.setattr(chat_client, "erase_user", lambda user: erase("chats", user), raising=False)
    monkeypatch.setattr(records_client, "ask", ask)
    return calls


def fill(db, user_id, email):
    """A row in every table there is."""

    db.add(models.User(id=user_id, username=user_id, email=email, password_hash=hash_password(PASSWORD)))
    db.flush()
    for mapper in Base.registry.mappers:
        if mapper.class_ in (models.User, models.AccountDeletion):
            continue
        values = {
            column.key: user_id if column.key in ("user_id", "admin_id") else datetime(2099, 1, 1) if isinstance(column.type, DateTime)
            or "Time" in type(column.type).__name__ else f"{user_id}-{column.key}"
            for column in mapper.columns
        }
        db.add(mapper.class_(**values))
    db.commit()


def rows(db):
    db.expire_all()
    return {table.name: [str(row) for row in db.execute(table.select())] for table in Base.metadata.sorted_tables}


@pytest.fixture
def alice(api, db):  # noqa: F811
    fill(db, "bob", "bob@example.com")
    fill(db, "alice", EMAIL)
    db.query(models.PasswordReset).delete()  # or she must choose a new password first
    db.query(models.BlockedUser).delete()
    db.commit()
    api.cookies.set(auth.SESSION_COOKIE_NAME, auth.create_session(db, "alice"))
    return "alice"


def delete(api, password=PASSWORD, confirm="DELETE"):  # noqa: F811
    return api.post("/api/account/delete", json={"password": password, "confirm": confirm}, headers={"Origin": ORIGIN})


def later(db):
    """The first pass was long enough ago."""

    db.query(models.AccountDeletion).update({"erased_at": auth._now() - account_delete.RESWEEP - timedelta(seconds=1)})
    db.commit()


def test_it_needs_a_login_the_password_and_the_word(api, alice, db, services):  # noqa: F811
    before = rows(db)
    assert delete(api, "wrong").status_code == 400
    assert delete(api, confirm="delete").status_code == 422
    assert delete(api, confirm="").status_code == 422
    after = rows(db)
    api.cookies.clear()
    assert delete(api).status_code == 401
    assert {name: len(found) for name, found in before.items()} == {name: len(found) for name, found in after.items()}
    assert services.erased == []


def test_nobody_can_use_the_account_from_that_moment(api, alice, db, services):  # noqa: F811
    old = api.cookies.get(auth.SESSION_COOKIE_NAME)
    assert delete(api).status_code == 202

    api.cookies.set(auth.SESSION_COOKIE_NAME, old)
    assert api.get("/api/me").status_code == 401
    # Someone who was just logging in: a session made after the mark does not work either
    api.cookies.set(auth.SESSION_COOKIE_NAME, auth.create_session(db, "alice"))
    assert api.get("/api/me").status_code == 401
    login = api.post("/api/login", json={"email": EMAIL, "password": PASSWORD}, headers={"Origin": ORIGIN})
    assert login.status_code == 401


def test_the_name_and_the_address_are_gone_at_once(api, alice, db, services):  # noqa: F811
    delete(api)
    text = str({name: [row for row in found if "bob" not in row] for name, found in rows(db).items()})
    assert EMAIL not in text


def test_in_the_end_only_the_other_user_is_left_in_every_table(api, alice, db, services):  # noqa: F811
    delete(api)
    asyncio.run(account_delete.step())
    asyncio.run(account_delete.step())  # too early for the second pass
    assert sorted(services.erased) == [("chats", "alice"), ("documents", "alice"), ("records", "alice")]
    assert db.get(models.User, "alice") is not None

    later(db)
    asyncio.run(account_delete.step())

    assert len(services.erased) == 6 and {user for _, user in services.erased} == {"alice"}
    left = rows(db)
    assert "alice" not in str(left)
    assert left.pop("account_deletions") == []
    # password_resets and blocked_users were emptied by the fixture
    assert {name for name, found in left.items() if not found} <= {"password_resets", "blocked_users"}


@pytest.mark.parametrize("name", ["documents", "chats", "records"])
def test_a_service_that_is_down_is_asked_again_and_the_others_erase_already(api, alice, db, services, name):  # noqa: F811
    services.down = {name}
    assert delete(api).status_code == 202
    asyncio.run(account_delete.step())
    assert len(services.erased) == 2 and db.query(models.AccountDeletion).one().erased_at is None

    services.down = set()
    asyncio.run(account_delete.step())  # what a restart does too: the mark is in the database
    db.expire_all()
    assert (name, "alice") in services.erased and db.query(models.AccountDeletion).one().erased_at is not None

    services.down = {name}
    later(db)
    asyncio.run(account_delete.step())
    db.expire_all()
    assert db.query(models.User).filter_by(id="alice").count() == 1  # the second pass must succeed too


def test_the_only_administrator_stays(api, alice, db, services):  # noqa: F811
    db.query(models.AdminUser).filter_by(user_id="bob").delete()
    db.commit()
    answer = delete(api)
    assert answer.status_code == 409 and "administrator" in answer.json()["detail"]
    assert db.query(models.AccountDeletion).count() == 0 and api.get("/api/me").status_code == 200


def test_an_administrator_does_not_see_or_change_it_any_more(api, alice, db, services):  # noqa: F811
    delete(api)
    db.query(models.BlockedUser).delete()
    db.commit()
    api.cookies.set(auth.SESSION_COOKIE_NAME, auth.create_session(db, "bob"))
    db.query(models.PasswordReset).delete()
    db.commit()
    listed = api.get("/api/admin/users")
    assert listed.status_code == 200 and [user["id"] for user in listed.json()["users"]] == ["bob"]
    assert listed.json()["total"] == 1
    assert api.post("/api/admin/users/alice/block", headers={"Origin": ORIGIN}).status_code == 404


def test_running_answers_and_tickets_end():
    async def go():
        turn = websocket.ChatTurn()
        turn.task = asyncio.create_task(asyncio.sleep(60))
        websocket._connections["alice"] = [{"chat": turn}]
        mine, other = tickets.issue("alice"), tickets.issue("bob")
        account_delete.stop_running("alice")
        await asyncio.gather(turn.task, return_exceptions=True)
        assert turn.task.cancelled() and tickets.lookup(mine) is None and tickets.lookup(other) == "bob"

    try:
        asyncio.run(go())
    finally:
        websocket._connections.pop("alice", None)
        tickets.reset()


def test_a_mail_says_so_and_the_log_names_nobody(api, alice, db, services, monkeypatch, caplog):  # noqa: F811
    sent = []
    db.query(models.EmailCheck).filter_by(user_id="alice").delete()  # confirmed
    db.commit()
    monkeypatch.setattr(mailer, "send_deleted", lambda to, when: sent.append(to))
    caplog.set_level(logging.DEBUG)

    delete(api)
    asyncio.run(account_delete.step())

    assert sent == [EMAIL]
    assert EMAIL not in caplog.text and PASSWORD not in caplog.text


def test_the_worker_starts_with_the_app(api, alice, db, services, monkeypatch):  # noqa: F811
    async def go():
        account_delete.start()
        try:
            for _ in range(200):
                await asyncio.sleep(0.01)
                if len(services.erased) == 3:
                    return True
        finally:
            await account_delete.stop()

    delete(api)
    services.erased.clear()
    db.query(models.AccountDeletion).update({"erased_at": None})
    db.commit()
    assert asyncio.run(go())
