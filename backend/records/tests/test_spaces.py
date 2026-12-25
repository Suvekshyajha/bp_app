"""Spaces: a name of the user's own that other things can be grouped under."""

import grpc
import pytest

import records_pb2 as pb
import space_repo
from database import SessionLocal, engine
from models import JournalEntry, TrackerList

IDS = [f"{n}0000000-2222-4333-8444-555555555555" for n in range(1, 9)]


async def make(records, name="Trip", space_id=IDS[0], user="u1"):
    return await records.CreateSpace(pb.SpaceRequest(user_id=user, id=space_id, name=name))


async def names(records, user="u1"):
    return [space.name for space in (await records.ListSpaces(pb.UserRequest(user_id=user))).spaces]


async def refused(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code()


@pytest.mark.asyncio
async def test_a_space_is_made_listed_read_renamed_and_deleted(records):
    made = await make(records, "  Semester   exams ")
    await make(records, "Trip", IDS[1])

    assert (made.id, made.name) == (IDS[0], "Semester exams")
    assert made.created_at
    assert await names(records) == ["Semester exams", "Trip"]  # oldest first

    renamed = await records.RenameSpace(pb.SpaceRequest(user_id="u1", id=IDS[0], name="Finals"))
    assert renamed.name == "Finals"
    assert (await records.GetSpace(pb.SpaceIdRequest(user_id="u1", id=IDS[0]))).name == "Finals"

    assert (await records.DeleteSpace(pb.SpaceIdRequest(user_id="u1", id=IDS[0]))).deleted
    assert not (await records.DeleteSpace(pb.SpaceIdRequest(user_id="u1", id=IDS[0]))).deleted
    assert await names(records) == ["Trip"]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["", "  ", "x" * 41, "\u200b\u200c\u200d", " \u200b "])
async def test_a_name_that_is_empty_or_too_long_is_refused(records, name):
    assert await refused(make(records, name)) == grpc.StatusCode.INVALID_ARGUMENT

    await make(records, "Trip")
    rename = records.RenameSpace(pb.SpaceRequest(user_id="u1", id=IDS[0], name=name))
    assert await refused(rename) == grpc.StatusCode.INVALID_ARGUMENT
    assert await names(records) == ["Trip"]


@pytest.mark.asyncio
async def test_forty_characters_are_allowed(records):
    assert (await make(records, "x" * 40)).name == "x" * 40


@pytest.mark.asyncio
async def test_a_name_is_used_once_per_user_ignoring_case(records):
    await make(records, "Trip")
    await make(records, "Exams", IDS[1])

    assert await refused(make(records, "trip", IDS[2])) == grpc.StatusCode.ALREADY_EXISTS
    rename = records.RenameSpace(pb.SpaceRequest(user_id="u1", id=IDS[1], name="TRIP"))
    assert await refused(rename) == grpc.StatusCode.ALREADY_EXISTS

    # Its own name in another case is fine, and so is another user's name
    assert (await records.RenameSpace(pb.SpaceRequest(user_id="u1", id=IDS[0], name="TRIP"))).name == "TRIP"
    assert (await make(records, "Trip", IDS[3], user="u2")).name == "Trip"


@pytest.mark.asyncio
async def test_there_is_a_most_per_user(records, monkeypatch):
    assert space_repo.MAX_SPACES_PER_USER == 20
    monkeypatch.setattr(space_repo, "MAX_SPACES_PER_USER", 2)
    await make(records, "One", IDS[0])
    await make(records, "Two", IDS[1])

    assert await refused(make(records, "Three", IDS[2])) == grpc.StatusCode.RESOURCE_EXHAUSTED
    await make(records, "Three", IDS[2], user="u2")


@pytest.mark.asyncio
async def test_another_users_space_does_not_exist(records):
    await make(records, "Trip")

    assert await refused(records.GetSpace(pb.SpaceIdRequest(user_id="u2", id=IDS[0]))) == grpc.StatusCode.NOT_FOUND
    rename = records.RenameSpace(pb.SpaceRequest(user_id="u2", id=IDS[0], name="Mine"))
    assert await refused(rename) == grpc.StatusCode.NOT_FOUND
    assert not (await records.DeleteSpace(pb.SpaceIdRequest(user_id="u2", id=IDS[0]))).deleted
    assert await names(records, "u2") == []
    assert await names(records) == ["Trip"]

    # An id that is taken by someone else is refused without touching theirs
    assert await refused(make(records, "Other", IDS[0], user="u2")) == grpc.StatusCode.ALREADY_EXISTS
    assert await names(records) == ["Trip"]


@pytest.mark.asyncio
async def test_a_bad_id_or_no_user_is_refused(records):
    assert await refused(make(records, space_id="not an id!")) == grpc.StatusCode.INVALID_ARGUMENT
    assert await refused(records.ListSpaces(pb.UserRequest())) == grpc.StatusCode.INVALID_ARGUMENT


def test_the_name_is_encrypted_at_rest():
    space_repo.create("u1", IDS[0], "Pokhara trip")

    with engine.connect() as db:
        stored = db.exec_driver_sql("SELECT name FROM spaces").scalar()

    assert "Pokhara" not in stored


def test_deleting_a_space_keeps_what_was_in_it_and_only_clears_the_users_own_tags():
    from datetime import date

    space_repo.create("u1", IDS[0], "Trip")

    with SessionLocal() as db:
        for user in ("u1", "u2"):  # u2's rows carry the same text as a tag: they are not u1's to change
            db.add(TrackerList(id=f"list-{user}", user_id=user, name="Food", kind="spending", space_id=IDS[0]))
            db.add(JournalEntry(id=f"entry-{user}", user_id=user, entry_date=date(2026, 12, 1), space_id=IDS[0]))
        db.add(TrackerList(id="list-other", user_id="u1", name="Books", kind="spending", space_id=IDS[1]))
        db.commit()

    assert space_repo.delete("u2", IDS[0]) is False
    assert space_repo.delete("u1", IDS[0]) is True

    with SessionLocal() as db:
        lists = {row.id: row.space_id for row in db.query(TrackerList)}
        entries = {row.id: row.space_id for row in db.query(JournalEntry)}

    assert lists == {"list-u1": None, "list-u2": IDS[0], "list-other": IDS[1]}
    assert entries == {"entry-u1": None, "entry-u2": IDS[0]}
