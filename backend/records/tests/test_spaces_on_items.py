"""Lists and journal entries in spaces: made in one, filtered, moved, and left behind when it is deleted."""

import grpc
import pytest
import pytest_asyncio

import records_pb2 as pb

Code = grpc.StatusCode
S1, S2, THEIRS = (f"{n}0000000-2222-4333-8444-555555555555" for n in (1, 2, 3))
E1, E2, E3 = (f"{n}0000000-2222-4333-8444-666666666666" for n in (1, 2, 3))
DAY = "2026-11-20"


@pytest_asyncio.fixture
async def spaces(records):
    for user, space in (("u1", S1), ("u1", S2), ("u2", THEIRS)):
        await records.CreateSpace(pb.SpaceRequest(user_id=user, id=space, name=f"Space {space[0]}"))


async def refused(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code(), error.value.details()


def new_list(records, name, space="", user="u1", **more):
    return records.CreateTrackerList(pb.CreateTrackerListRequest(
        user_id=user, name=name, kind="spending", space_id=space, **more))


def write(records, entry, space="", user="u1", day=DAY, mood=0, title="Title"):
    return records.SaveJournal(pb.SaveJournalRequest(
        user_id=user, id=entry, title=title, content="words", entry_date=day, mood=mood, space_id=space))


async def lists(records, user="u1"):
    found = await records.ListTrackerLists(pb.UserRequest(user_id=user))

    return {item.name: item.space_id for item in found.lists}


async def entries(records, space="", user="u1", **more):
    found = await records.ListJournal(pb.ListJournalRequest(user_id=user, limit=50, space_id=space, **more))

    return {item.id for item in found.entries}, found.total, found.matched


def move(item, space, user="u1"):
    return pb.MoveToSpaceRequest(user_id=user, id=item, space_id=space)


@pytest.mark.asyncio
async def test_a_list_is_made_in_a_space_and_shows_it(records, spaces):
    made = (await new_list(records, "Books", S1)).list
    await new_list(records, "Food")

    assert made.space_id == S1
    assert await lists(records) == {"Expenses": "", "Books": S1, "Food": ""}


@pytest.mark.asyncio
async def test_a_moved_list_keeps_its_records_budget_and_checklist(records, spaces):
    made = (await new_list(records, "Shopping", S1, checklist=True)).list
    await records.SaveRecord(pb.SaveRecordRequest(
        user_id="u1", id=E1, amount="60", unit="Rs", category="milk", entry_date=DAY, list_id=made.id))
    await records.SetBudget(pb.SetBudgetRequest(user_id="u1", list_id=made.id, amount="500", unit="Rs"))

    await records.MoveTrackerList(move(made.id, S2))
    found = next(i for i in (await records.ListTrackerLists(pb.UserRequest(user_id="u1"))).lists if i.id == made.id)
    assert (found.space_id, found.count, found.checklist, found.budget) == (S2, 1, True, "500")

    await records.MoveTrackerList(move(made.id, ""))
    assert (await lists(records))["Shopping"] == ""


@pytest.mark.asyncio
async def test_journal_lists_and_days_hold_one_space_or_everything(records, spaces):
    await write(records, E1, S1, mood=5, title="alpha")
    await write(records, E2, S2, mood=1, title="alpha")
    await write(records, E3)

    assert await entries(records, S1) == ({E1}, 1, 1)
    assert await entries(records, S1, query="alpha") == ({E1}, 1, 1)
    assert await entries(records) == ({E1, E2, E3}, 3, 3)

    async def days(method, space):
        return await getattr(records, method)(pb.JournalRangeRequest(user_id="u1", date_from=DAY, date_to=DAY, space_id=space))

    inside, everywhere = await days("JournalDays", S1), await days("JournalDays", "")
    assert [(d.count, d.mood) for d in inside.days] == [(1, 5)]
    assert [(d.count, d.mood) for d in everywhere.days] == [(3, 3)]
    assert [i.id for i in (await days("JournalIdsBetween", S1)).items] == [E1]
    assert list((await days("JournalEntryDays", S2)).days) == [DAY]


@pytest.mark.asyncio
async def test_the_vectors_of_one_space_can_be_asked_for(records, spaces):
    await write(records, E1, S1)
    await write(records, E2, S2)
    waiting = await records.JournalWithoutVector(pb.JournalWithoutVectorRequest(user_id="u1"))

    for entry in waiting.entries:
        await records.SetJournalVector(pb.SetJournalVectorRequest(
            user_id="u1", id=entry.id, vector="[1]", updated_at=entry.updated_at))

    async def versions(space=""):
        found = await records.JournalVectorVersions(pb.JournalVectorVersionsRequest(user_id="u1", space_id=space))
        return {item.id for item in found.versions}

    assert (await versions(S1), await versions()) == ({E1}, {E1, E2})

    await records.MoveJournalEntry(move(E1, S2))
    assert await versions(S2) == {E1, E2}  # a move does not ask for the text to be embedded again


@pytest.mark.asyncio
async def test_an_entry_moves_and_an_edit_keeps_its_space(records, spaces):
    assert (await write(records, E1, S1)).space_id == S1
    await records.MoveJournalEntry(move(E1, S2))

    assert (await write(records, E1, S1, title="Changed")).space_id == S2  # the space is for a new entry only
    assert (await records.GetJournal(pb.JournalIdRequest(user_id="u1", id=E1))).space_id == S2

    await records.MoveJournalEntry(move(E1, ""))
    assert await entries(records, S2) == (set(), 0, 0)


@pytest.mark.asyncio
async def test_only_the_users_own_spaces_and_items_count(records, spaces):
    missing = (Code.NOT_FOUND, "Space not found.")
    made = (await new_list(records, "Books")).list
    await write(records, E1)

    for space in (THEIRS, "nothing"):
        assert await refused(new_list(records, "Other", space)) == missing
        assert await refused(write(records, E2, space)) == missing
        assert await refused(records.MoveTrackerList(move(made.id, space))) == missing
        assert await refused(records.MoveJournalEntry(move(E1, space))) == missing

    assert await refused(records.MoveTrackerList(move(made.id, THEIRS, "u2"))) == (Code.NOT_FOUND, "List not found.")
    assert await refused(records.MoveJournalEntry(move(E1, THEIRS, "u2"))) == (Code.NOT_FOUND, "Entry not found.")

    assert await lists(records) == {"Expenses": "", "Books": ""}
    assert await entries(records) == ({E1}, 1, 1)
    assert await entries(records, S1, user="u2") == (set(), 0, 0)


@pytest.mark.asyncio
async def test_deleting_a_space_keeps_what_was_in_it(records, spaces):
    await new_list(records, "Books", S1)
    await new_list(records, "Food", S2)
    await write(records, E1, S1)

    await records.DeleteSpace(pb.SpaceIdRequest(user_id="u1", id=S1))

    assert await lists(records) == {"Expenses": "", "Books": "", "Food": S2}
    assert await entries(records) == ({E1}, 1, 1)
    assert (await records.GetJournal(pb.JournalIdRequest(user_id="u1", id=E1))).space_id == ""
