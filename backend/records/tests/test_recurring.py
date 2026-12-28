"""Recurring expenses: each day of a rule is added once, whatever happens in between."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import grpc
import pytest

import records_pb2 as pb
import recurring_repo
import tracker_lists
import tracker_repo
from database import SessionLocal
from models import Recurring

A, B = "user-a", "user-b"
TODAY = datetime.now(timezone.utc).date()


def at(day, hour=12):
    return datetime(day.year, day.month, day.day, hour)


async def make_list(records, user=A, name="Home", kind="spending"):
    return tracker_lists.create_list(user, name, kind)["id"]


def rule(list_id, user=A, **changes):
    values = {"id": "rule-1", "amount": "8000", "unit": "Rs", "category": "rent", "repeat": "monthly", "start": TODAY.isoformat(), "zone": "UTC"}

    return pb.Recurring(user_id=user, list_id=list_id, **{**values, **changes})


def rows(user=A):
    return sorted((item["date"], str(item["amount"]), item["category"]) for item in tracker_repo.list_records(user, None, None, None, 500)["items"])


def move(**changes):
    with SessionLocal() as db:
        for key, value in changes.items():
            setattr(db.get(Recurring, "rule-1"), key, value)
        db.commit()


async def refused(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code()


@pytest.mark.asyncio
async def test_todays_is_added_once_and_the_user_is_named(records):
    home = await make_list(records)
    saved = await records.SaveRecurring(rule(home))
    assert saved.next == TODAY.isoformat() and saved.user_id == ""

    assert list((await records.AddDueRecurring(pb.ClaimDueRequest())).user_ids) == [A]
    assert list((await records.AddDueRecurring(pb.ClaimDueRequest())).user_ids) == []
    assert rows() == [(TODAY, "8000", "rent")]
    assert (await records.ListRecurring(pb.UserRequest(user_id=A))).rules[0].next > TODAY.isoformat()


@pytest.mark.asyncio
async def test_what_was_missed_is_added_on_its_own_days_and_the_31st_is_kept(records):
    home = await make_list(records)
    await records.SaveRecurring(rule(home))
    move(start_on=date(2026, 1, 31), next_on=date(2026, 1, 31), next_at=at(date(2026, 1, 31), 0))
    recurring_repo.add_due(at(date(2026, 4, 30)))

    assert [day for day, *_ in rows()] == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)]
    assert recurring_repo.list_all(A)[0]["next"] == date(2026, 5, 31)


@pytest.mark.asyncio
async def test_a_crash_before_the_rule_moved_on_adds_nothing_twice(records):
    home = await make_list(records)
    await records.SaveRecurring(rule(home))
    recurring_repo.add_due()
    move(next_on=TODAY, next_at=at(TODAY, 0), last_on=None)

    assert recurring_repo.add_due(at(TODAY)) == [] and len(rows()) == 1
    assert recurring_repo.list_all(A)[0]["next"] > TODAY


@pytest.mark.asyncio
async def test_two_callers_at_once_add_one(records):
    home = await make_list(records)
    await records.SaveRecurring(rule(home))

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: recurring_repo.add_due(), range(4)))

    assert len(rows()) == 1


@pytest.mark.asyncio
async def test_a_long_gap_is_worked_off_in_steps(records):
    home = await make_list(records)
    await records.SaveRecurring(rule(home, repeat="daily"))
    first = TODAY - timedelta(days=39)
    move(start_on=first, next_on=first, next_at=at(first, 0))
    recurring_repo.add_due(at(TODAY))
    assert len(rows()) == recurring_repo.MAX_DAYS_AT_ONCE
    recurring_repo.add_due(at(TODAY))
    assert len(rows()) == 40


@pytest.mark.asyncio
async def test_a_record_the_user_deleted_does_not_come_back(records):
    home = await make_list(records)
    await records.SaveRecurring(rule(home))
    recurring_repo.add_due()
    tracker_repo.delete_record(A, recurring_repo._record_id("rule-1", TODAY))
    await records.SaveRecurring(rule(home, amount="9000"))
    recurring_repo.add_due()

    assert rows() == []


@pytest.mark.asyncio
async def test_a_change_counts_from_now_on_and_a_pause_leaves_a_gap(records):
    home = await make_list(records)
    await records.SaveRecurring(rule(home, repeat="daily"))
    recurring_repo.add_due(at(TODAY))
    await records.SaveRecurring(rule(home, repeat="daily", amount="9000", paused=True))
    recurring_repo.add_due(at(TODAY + timedelta(days=3)))
    assert rows() == [(TODAY, "8000", "rent")]

    # Resumed: what lies behind is not made up for (days are read against the real clock here)
    move(start_on=TODAY - timedelta(days=30), last_on=TODAY - timedelta(days=10))
    resumed = await records.SaveRecurring(rule(home, repeat="daily", amount="9000", start=(TODAY - timedelta(days=30)).isoformat()))
    assert resumed.next == TODAY.isoformat() and not resumed.paused


@pytest.mark.asyncio
async def test_it_ends(records):
    home = await make_list(records)
    end = TODAY + timedelta(days=1)
    await records.SaveRecurring(rule(home, repeat="daily", end=end.isoformat()))
    recurring_repo.add_due(at(TODAY + timedelta(days=9)))

    assert [day for day, *_ in rows()] == [TODAY, end]
    assert (await records.ListRecurring(pb.UserRequest(user_id=A))).rules[0].next == ""
    assert await refused(records.SaveRecurring(rule(home, id="rule-2", start="2026-01-01", end="2026-02-01"))) == grpc.StatusCode.FAILED_PRECONDITION


@pytest.mark.asyncio
async def test_the_day_begins_where_the_user_is(records):
    home = await make_list(records)
    day = TODAY + timedelta(days=2)
    await records.SaveRecurring(rule(home, start=day.isoformat(), zone="Asia/Kathmandu"))

    recurring_repo.add_due(at(day - timedelta(days=1), 18))
    assert rows() == []
    recurring_repo.add_due(at(day - timedelta(days=1), 19))  # 00:45 in Kathmandu
    assert rows() == [(day, "8000", "rent")]


@pytest.mark.asyncio
async def test_with_no_room_it_waits_and_says_why(records, monkeypatch):
    home = await make_list(records)
    await records.SaveRecurring(rule(home))
    monkeypatch.setattr(tracker_repo, "MAX_RECORDS_PER_USER", 0)
    assert recurring_repo.add_due() == [A]

    (held,) = (await records.ListRecurring(pb.UserRequest(user_id=A))).rules
    assert held.paused and held.stopped == "full" and held.next == TODAY.isoformat() and rows() == []

    monkeypatch.setattr(tracker_repo, "MAX_RECORDS_PER_USER", 100)
    assert (await records.SaveRecurring(rule(home))).stopped == ""
    recurring_repo.add_due()
    assert len(rows()) == 1


@pytest.mark.asyncio
async def test_a_deleted_list_takes_its_rules_with_it(records):
    home, other = await make_list(records), await make_list(records, name="Other")
    await records.SaveRecurring(rule(home))
    await records.SaveRecurring(rule(other, id="rule-2"))
    await records.DeleteTrackerList(pb.TrackerListIdRequest(user_id=A, list_id=home))

    assert [one.id for one in (await records.ListRecurring(pb.UserRequest(user_id=A))).rules] == ["rule-2"]


@pytest.mark.asyncio
async def test_nobody_reaches_anothers_rule_or_list(records):
    home, theirs = await make_list(records), await make_list(records, user=B)
    await records.SaveRecurring(rule(home))

    assert await refused(records.SaveRecurring(rule(theirs, id="rule-9"))) == grpc.StatusCode.NOT_FOUND
    assert await refused(records.SaveRecurring(rule(theirs, user=B))) == grpc.StatusCode.NOT_FOUND
    assert not (await records.DeleteRecurring(pb.RecordIdRequest(user_id=B, id="rule-1"))).deleted
    assert not (await records.ListRecurring(pb.UserRequest(user_id=B))).rules
    assert (await records.DeleteRecurring(pb.RecordIdRequest(user_id=A, id="rule-1"))).deleted


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    {"amount": "0"}, {"amount": "lots"}, {"category": " "}, {"repeat": "none"}, {"repeat": "yearly"}, {"start": "soon"}, {"end": "never"}, {"zone": "Mars/One"}, {"id": ""},
])
async def test_what_is_not_valid_is_refused(records, change):
    assert await refused(records.SaveRecurring(rule(await make_list(records), **change))) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_only_a_spending_list_and_a_limit(records, monkeypatch):
    gym = await make_list(records, name="Gym", kind="workout")
    assert await refused(records.SaveRecurring(rule(gym))) == grpc.StatusCode.NOT_FOUND

    monkeypatch.setattr(recurring_repo, "MAX_RULES_PER_USER", 1)
    home = await make_list(records)
    await records.SaveRecurring(rule(home))
    assert await refused(records.SaveRecurring(rule(home, id="rule-2"))) == grpc.StatusCode.RESOURCE_EXHAUSTED
    assert (await records.SaveRecurring(rule(home, amount="5"))).amount == "5"


@pytest.mark.asyncio
async def test_one_that_cannot_be_read_holds_up_nobody_else_and_is_tried_again(records):
    from database import engine

    await records.SaveRecurring(rule(await make_list(records), id="rule-bad"))
    await records.SaveRecurring(rule(await make_list(records, user=B), user=B, id="rule-good"))
    with engine.begin() as db:
        db.exec_driver_sql("UPDATE recurring SET category = 'enc:v1:not-readable' WHERE id = 'rule-bad'")
    now = recurring_repo._now()

    assert recurring_repo.add_due(now) == [B]
    assert len(rows(B)) == 1
    with SessionLocal() as db:
        assert db.query(Recurring.next_at, Recurring.next_on).filter(Recurring.id == "rule-bad").one() == (now + timedelta(hours=1), TODAY)
