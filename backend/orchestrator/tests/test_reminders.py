"""Reminder routes, and what the timer does with those that are due."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import grpc
import pytest

import email_checks
import mailer
import models
import records_client
import records_pb2 as pb
import relay_worker
import reminders
import timed_work
import websocket
from rate_limit import SlidingWindowRateLimiter

ID = "11111111-2222-4333-8444-555555555555"
BODY = {"text": "call the bank", "day": "2027-01-04", "time": "09:00", "zone": "Asia/Kathmandu", "repeat": "weekly"}
DUE = datetime(2027, 1, 4, 3, 15, tzinfo=timezone.utc)


def one(user_id="", email=False, late=False, text="call the bank"):
    found = pb.Reminder(id=ID, text=text, day="2027-01-04", time="09:00", zone="Asia/Kathmandu", repeat="none", user_id=user_id, email=email, late=late)
    found.due_at.FromDatetime(DUE)
    return found


@pytest.fixture
def calls(app, session_factory, monkeypatch):
    app.include_router(reminders.router, prefix="/api")
    monkeypatch.setattr(reminders, "reminders_limiter", SlidingWindowRateLimiter(1000, 60))
    monkeypatch.setattr(reminders.database, "SessionLocal", session_factory)
    box = SimpleNamespace(seen=[], fail=None, due=[], told=[], mails=[], deleted=True)

    def claim():
        due, box.due = box.due[:2], box.due[2:]  # small batches, then none
        return pb.RemindersResponse(reminders=due)

    async def ask(method, message, user_id):
        box.seen.append((method, user_id, message))
        if box.fail:
            raise box.fail
        return {
            "ListReminders": lambda: pb.RemindersResponse(reminders=[one()]),
            "SaveReminder": lambda: one(),
            "DeleteReminder": lambda: pb.DeletedResponse(deleted=box.deleted),
            "SeeReminder": lambda: pb.DeletedResponse(deleted=True),
            "ClaimDueReminders": claim,
        }[method]()

    monkeypatch.setattr(records_client, "ask", ask)
    monkeypatch.setattr(websocket, "tell_user", lambda user_id, payload: box.told.append((user_id, payload)))
    monkeypatch.setattr(mailer, "send_reminder", lambda *mail: box.mails.append(mail))
    return box


@pytest.fixture
def mail_on(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example")
    monkeypatch.setenv("EMAIL_VERIFICATION", "true")


def test_every_route_uses_the_sessions_user(calls, logged_in, user):
    listed = logged_in.get("/api/reminders").json()
    assert listed["reminders"][0]["due_at"] == DUE.isoformat() and listed["reminders"][0]["next_at"] is None
    assert listed["email_available"] is False

    assert logged_in.put(f"/api/reminders/{ID}", json={**BODY, "user_id": "someone-else"}).status_code == 200
    assert logged_in.post(f"/api/reminders/{ID}/seen", json={"due_at": DUE.isoformat()}).status_code == 204
    assert logged_in.delete(f"/api/reminders/{ID}").status_code == 204

    assert [who for _, who, _ in calls.seen] == [user.id] * 4
    assert calls.seen[2][2].due_at.ToDatetime(tzinfo=timezone.utc) == DUE
    assert calls.told == [(user.id, {"type": "reminders_changed"})] * 3


def test_nobody_without_a_session(calls, client):
    assert client.get("/api/reminders").status_code == 401
    assert client.put(f"/api/reminders/{ID}", json=BODY).status_code == 401
    assert calls.seen == []


@pytest.mark.parametrize("change", [{"text": "  "}, {"text": "x" * 201}, {"time": "9am"}, {"time": "1\u0967:00"}, {"day": "soon"}, {"repeat": "yearly"}])
def test_what_is_not_valid_never_reaches_records(calls, logged_in, change):
    assert logged_in.put(f"/api/reminders/{ID}", json={**BODY, **change}).status_code == 422
    assert calls.seen == []


@pytest.mark.parametrize("due_at", ["0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-14:00"])
def test_a_time_at_the_end_of_the_calendar_is_refused(calls, logged_in, due_at):
    assert logged_in.post(f"/api/reminders/{ID}/seen", json={"due_at": due_at}).status_code == 422
    assert calls.seen == []


@pytest.mark.parametrize("error, status", [
    (records_client.RecordsRefused(grpc.StatusCode.NOT_FOUND), 404),
    (records_client.RecordsRefused(grpc.StatusCode.FAILED_PRECONDITION, "That time has already passed."), 422),
    (records_client.RecordsRefused(grpc.StatusCode.RESOURCE_EXHAUSTED, "You can have at most 100 reminders."), 409),
    (records_client.RecordsRefused(grpc.StatusCode.INTERNAL, "secret detail"), 503),
    (records_client.RecordsDown(), 503),
])
def test_why_it_was_refused(calls, logged_in, error, status):
    calls.fail = error
    answer = logged_in.put(f"/api/reminders/{ID}", json=BODY)

    assert answer.status_code == status and "secret" not in answer.text


def test_mail_only_to_a_confirmed_address(calls, logged_in, user, db, mail_on):
    asked = {**BODY, "email": True}
    assert logged_in.get("/api/reminders").json()["email_available"] is True
    assert logged_in.put(f"/api/reminders/{ID}", json=asked).status_code == 200

    email_checks.add(db, user.id)
    db.commit()
    assert logged_in.get("/api/reminders").json()["email_available"] is False
    assert logged_in.put(f"/api/reminders/{ID}", json=asked).json()["detail"] == reminders.NO_MAIL


def test_no_mail_while_addresses_are_never_confirmed(calls, logged_in, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example")
    monkeypatch.setenv("EMAIL_VERIFICATION", "false")

    assert logged_in.put(f"/api/reminders/{ID}", json={**BODY, "email": True}).status_code == 422


def test_what_is_due_is_told_without_its_text_and_mailed_if_wanted(calls, user, mail_on):
    calls.due = [one(user.id, email=True, late=True), one(user.id), one("gone", email=True)]

    assert asyncio.run(reminders.send_due()) == 3
    assert sorted(calls.told, key=str) == sorted([(who, {"type": "reminders_changed"}) for who in (user.id, "gone")], key=str)
    assert calls.mails == [(user.email, "call the bank", True)]


def test_a_blocked_account_gets_no_mail(calls, user, db, mail_on):
    db.add(models.BlockedUser(user_id=user.id))
    db.commit()
    calls.due = [one(user.id, email=True)]
    asyncio.run(reminders.send_due())

    assert calls.mails == []


def test_one_failed_mail_does_not_cost_the_others(calls, user, mail_on, monkeypatch):
    sent = []

    def send(address, text, late):
        if text == "first":
            raise OSError
        sent.append(text)

    monkeypatch.setattr(mailer, "send_reminder", send)
    calls.due = [one(user.id, email=True, text="first"), one(user.id, email=True, text="second")]
    asyncio.run(reminders.send_due())

    assert sent == ["second"]


def test_the_timer_goes_on_when_records_is_down(calls, caplog):
    calls.fail = records_client.RecordsDown()
    asyncio.run(timed_work.step())
    calls.fail = RuntimeError("broken")
    asyncio.run(timed_work.step())

    assert "not available" in caplog.text and "Timed work failed" in caplog.text


def test_the_chat_service_can_never_claim_everyones_reminders():
    assert {"ClaimDueReminders", "AddDueRecurring"} <= relay_worker.NOT_RELAYED
    # Any later call that names no user must be thought about here too
    service = pb.DESCRIPTOR.services_by_name["RecordsService"]
    nameless = {method.name for method in service.methods if "user_id" not in method.input_type.fields_by_name}
    assert nameless - {"Health"} <= relay_worker.NOT_RELAYED


def test_a_mail_keeps_the_text_out_of_the_subject():
    mail = mailer.build_reminder("a@example.com", "call the clinic", True)

    assert "clinic" not in mail["Subject"] and "call the clinic" in mail.get_content() and "late" in mail.get_content()


def test_an_open_page_is_told_and_a_broken_one_harms_nobody():
    got = []

    async def good(payload):
        got.append(payload)

    async def broken(payload):
        raise RuntimeError

    async def run():
        websocket._senders["u"] = [broken, good]
        try:
            websocket.tell_user("u", {"type": "x"})
            websocket.tell_user("nobody", {"type": "x"})
            await asyncio.sleep(0.01)
        finally:
            del websocket._senders["u"]

    asyncio.run(run())
    assert got == [{"type": "x"}]
