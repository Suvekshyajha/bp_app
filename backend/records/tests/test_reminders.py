"""Reminders: each goes off once, for its own user, also after the service was away."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import grpc
import pytest

import records_pb2 as pb
import reminder_repo
from database import SessionLocal, engine
from models import Reminder

A, B = "user-a", "user-b"
NOW = datetime.now(timezone.utc).replace(tzinfo=None, second=0, microsecond=0)


def request(user=A, reminder="r-1", minutes=60, **changes):
    at = NOW + timedelta(minutes=minutes)
    values = {"text": "call the bank", "day": at.date().isoformat(), "time": at.strftime("%H:%M"), "zone": "UTC", "repeat": "none"}

    return pb.SaveReminderRequest(user_id=user, id=reminder, **{**values, **changes})


async def refused(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code()


def pretend_due(reminder, ago):
    with SessionLocal() as db:
        db.get(Reminder, reminder).next_at = NOW - ago
        db.commit()


@pytest.mark.asyncio
async def test_it_goes_off_once_and_stays_in_the_bell_until_seen(records):
    await records.SaveReminder(request())
    assert not (await records.ClaimDueReminders(pb.ClaimDueRequest())).reminders

    pretend_due("r-1", timedelta(minutes=1))
    (found,) = (await records.ClaimDueReminders(pb.ClaimDueRequest())).reminders
    assert (found.user_id, found.text, found.late, found.seen) == (A, "call the bank", False, False)
    assert not found.HasField("next_at")
    assert not (await records.ClaimDueReminders(pb.ClaimDueRequest())).reminders

    (listed,) = (await records.ListReminders(pb.UserRequest(user_id=A))).reminders
    assert not listed.seen and listed.user_id == ""
    assert not (await records.SeeReminder(pb.SeeReminderRequest(user_id=B, id="r-1", due_at=listed.due_at))).deleted
    assert (await records.SeeReminder(pb.SeeReminderRequest(user_id=A, id="r-1", due_at=listed.due_at))).deleted
    assert (await records.ListReminders(pb.UserRequest(user_id=A))).reminders[0].seen


@pytest.mark.asyncio
async def test_missed_for_days_it_goes_off_once_late_and_then_goes_on(records):
    await records.SaveReminder(request(repeat="daily"))
    pretend_due("r-1", timedelta(days=5))

    (found,) = (await records.ClaimDueReminders(pb.ClaimDueRequest())).reminders
    assert found.late and found.next_at.ToDatetime() > datetime.now(timezone.utc).replace(tzinfo=None)
    assert not (await records.ClaimDueReminders(pb.ClaimDueRequest())).reminders


@pytest.mark.asyncio
async def test_seeing_an_old_one_does_not_hide_a_new_one(records):
    await records.SaveReminder(request(repeat="daily"))
    pretend_due("r-1", timedelta(days=1))
    (first,) = (await records.ClaimDueReminders(pb.ClaimDueRequest())).reminders
    pretend_due("r-1", timedelta(minutes=1))
    await records.ClaimDueReminders(pb.ClaimDueRequest())

    assert not (await records.SeeReminder(pb.SeeReminderRequest(user_id=A, id="r-1", due_at=first.due_at))).deleted


@pytest.mark.asyncio
async def test_two_callers_at_once_never_both_get_one(records):
    for at in range(12):
        await records.SaveReminder(request(reminder=f"r-{at}"))
        pretend_due(f"r-{at}", timedelta(minutes=1))

    with ThreadPoolExecutor(4) as pool:
        found = [item["id"] for part in pool.map(lambda _: reminder_repo.claim_due(), range(4)) for item in part]

    assert sorted(found) == sorted(f"r-{at}" for at in range(12))


@pytest.mark.asyncio
async def test_a_save_sent_again_changes_nothing_and_an_edit_starts_anew(records):
    await records.SaveReminder(request())
    pretend_due("r-1", timedelta(minutes=1))
    await records.ClaimDueReminders(pb.ClaimDueRequest())

    assert not (await records.SaveReminder(request())).HasField("next_at")
    changed = await records.SaveReminder(request(minutes=120))
    assert changed.HasField("next_at") and changed.seen and not changed.HasField("due_at")
    assert len((await records.ListReminders(pb.UserRequest(user_id=A))).reminders) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [
    {"text": " "}, {"text": "x" * 201}, {"day": "2026-02-30"}, {"day": "2000-01-01"}, {"day": "2099-01-01"},
    {"time": "25:00"}, {"zone": "Mars/Base"}, {"repeat": "yearly"}, {"reminder": ""},
])
async def test_what_is_not_valid(records, changes):
    assert await refused(records.SaveReminder(request(**changes))) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_a_time_that_has_passed_is_refused_unless_it_repeats(records):
    assert await refused(records.SaveReminder(request(minutes=-5))) == grpc.StatusCode.FAILED_PRECONDITION
    assert (await records.SaveReminder(request(minutes=-5, repeat="weekly"))).HasField("next_at")


@pytest.mark.asyncio
async def test_another_user_cannot_change_see_or_delete_it(records):
    await records.SaveReminder(request())

    assert await refused(records.SaveReminder(request(user=B, text="mine now"))) == grpc.StatusCode.NOT_FOUND
    assert not (await records.DeleteReminder(pb.RecordIdRequest(user_id=B, id="r-1"))).deleted
    assert not (await records.ListReminders(pb.UserRequest(user_id=B))).reminders
    assert (await records.ListReminders(pb.UserRequest(user_id=A))).reminders[0].text == "call the bank"
    assert (await records.DeleteReminder(pb.RecordIdRequest(user_id=A, id="r-1"))).deleted


@pytest.mark.asyncio
async def test_the_cap_and_the_text_at_rest(records, monkeypatch):
    monkeypatch.setattr(reminder_repo, "MAX_REMINDERS_PER_USER", 1)
    await records.SaveReminder(request())
    assert await refused(records.SaveReminder(request(reminder="r-2"))) == grpc.StatusCode.RESOURCE_EXHAUSTED

    with engine.connect() as connection:
        assert "bank" not in connection.exec_driver_sql("SELECT text FROM reminders").scalar()


@pytest.mark.asyncio
async def test_erasing_the_account_takes_them(records):
    await records.SaveReminder(request())
    await records.SaveReminder(request(user=B, reminder="r-2"))
    await records.EraseUser(pb.UserRequest(user_id=A))

    assert not (await records.ListReminders(pb.UserRequest(user_id=A))).reminders
    assert (await records.ListReminders(pb.UserRequest(user_id=B))).reminders


def spoil(table, row):
    with engine.begin() as db:
        db.exec_driver_sql(f"UPDATE {table} SET {row[1]} = 'enc:v1:not-readable' WHERE id = '{row[0]}'")


@pytest.mark.asyncio
async def test_a_repeating_one_can_be_changed_long_after_its_first_day(records):
    begun = (NOW - timedelta(days=40)).date().isoformat()

    assert (await records.SaveReminder(request(day=begun, repeat="daily"))).day == begun
    assert (await records.SaveReminder(request(day=begun, repeat="daily", text="call mum"))).text == "call mum"
    assert await refused(records.SaveReminder(request(reminder="r-2", day=begun))) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_one_that_cannot_be_read_holds_up_nobody_else(records):
    for user, reminder in ((A, "r-bad"), (B, "r-good")):
        await records.SaveReminder(request(user, reminder))
        pretend_due(reminder, timedelta(minutes=1))
    spoil("reminders", ("r-bad", "text"))

    found = {item.user_id: item.text for item in (await records.ClaimDueReminders(pb.ClaimDueRequest())).reminders}

    assert found == {A: "", B: "call the bank"}
    assert not (await records.ClaimDueReminders(pb.ClaimDueRequest())).reminders


def test_many_at_one_time_come_in_small_batches(monkeypatch):
    for i in range(5):
        reminder_repo.save(A, f"r-{i}", "x", (NOW + timedelta(days=1)).date(), "09:00", "UTC", "none", False)
        pretend_due(f"r-{i}", timedelta(minutes=1))
    monkeypatch.setattr(reminder_repo, "MAX_CLAIMED", 2)

    assert [len(reminder_repo.claim_due()) for _ in range(4)] == [2, 2, 1, 0]
