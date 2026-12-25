"""Lists and journal entries in spaces, from the browser's calls down to the real records service."""

import asyncio
import uuid
from datetime import date

import grpc
import pytest

import chat_pb2 as pb
import journal_repo
import journal_search
import llm
import records_client
import records_pb2
import tracker_lists
from test_conversation_spaces import history_call, refused

USER = "u1"
DAY = date(2026, 11, 20)


@pytest.fixture
def spaces(session_factory, monkeypatch):
    """Two spaces of the user's; the entries are all alike to the embedding model."""

    alike = {"dense": [1.0, 0.0]}
    monkeypatch.setattr(journal_search.embeddings, "embed_query", lambda text: alike, raising=False)
    monkeypatch.setattr(journal_search.embeddings, "embed_messages", lambda texts: [alike for _ in texts], raising=False)
    monkeypatch.setattr(journal_search, "index_later", lambda user_id: None)
    journal_search.clear_caches()
    made = [str(uuid.uuid4()), str(uuid.uuid4())]

    for number, space in enumerate(made):
        records_client.call("CreateSpace", records_pb2.SpaceRequest(user_id=USER, id=space, name=f"Space {number}"))

    yield made

    for space in made:
        records_client.call("DeleteSpace", records_pb2.SpaceIdRequest(user_id=USER, id=space))


def write(space="", title="Title", mood=0, entry_id=None):
    saved = history_call("SaveJournal", pb.JournalEntry(
        user_id=USER, id=entry_id or str(uuid.uuid4()), title=title, content="words",
        entry_date=DAY.isoformat(), mood=mood, space_id=space))
    assert saved.space_id == space

    return saved.id


def test_lists_are_made_and_listed_by_space(spaces):
    one, two = spaces
    made = history_call("CreateTrackerList", pb.TrackerListItem(user_id=USER, name="Books", kind="spending", space_id=one))
    history_call("CreateTrackerList", pb.TrackerListItem(user_id=USER, name="Food", kind="spending"))

    def names(space=""):
        found = history_call("ListTrackerLists", pb.ListTrackerListsRequest(user_id=USER, space_id=space))
        return {item.name: item.space_id for item in found.lists}

    assert made.space_id == one
    assert (names(one), names(two)) == ({"Books": one}, {})
    assert names() == {"Expenses": "", "Books": one, "Food": ""}

    renamed = history_call("RenameTrackerList", pb.TrackerListItem(user_id=USER, id=made.id, name="Novels"))
    assert renamed.space_id == one


def test_a_space_that_is_gone_is_said_so_and_makes_nothing(spaces):
    gone = str(uuid.uuid4())

    assert refused("CreateTrackerList", pb.TrackerListItem(user_id=USER, name="Books", kind="spending", space_id=gone)) == grpc.StatusCode.NOT_FOUND
    assert refused("SaveJournal", pb.JournalEntry(
        user_id=USER, id=str(uuid.uuid4()), title="x", entry_date=DAY.isoformat(), space_id=gone)) == grpc.StatusCode.NOT_FOUND
    assert "Books" not in {item["name"] for item in tracker_lists.all_lists(USER)}


@pytest.mark.parametrize("topic", [False, True])
def test_the_journal_is_listed_and_searched_by_space(spaces, topic):
    one, two = spaces
    first, second, loose = write(one), write(two), write()

    def found(space="", **more):
        reply = history_call("ListJournal", pb.ListJournalRequest(
            user_id=USER, query="words" if topic else "", topic=topic, limit=20, space_id=space, **more))
        assert reply.matched == len(reply.entries)
        return {entry.id: entry.space_id for entry in reply.entries}, reply.total

    assert found(one) == ({first: one}, 1)
    assert found(two) == ({second: two}, 1)
    assert found() == ({first: one, second: two, loose: ""}, 3)


def test_a_search_by_meaning_alone_stays_in_the_space(spaces):
    one, two = spaces
    first = write(one)
    write(two)

    found = asyncio.run(journal_search.search(USER, "something else", limit=20, space_id=one))
    assert [item["id"] for item in found["items"]] == [first]


def test_days_count_one_space(spaces):
    one, two = spaces
    write(one, mood=5)
    write(two, mood=1)

    def days(space=""):
        reply = history_call("JournalDays", pb.JournalDaysRequest(
            user_id=USER, date_from=DAY.isoformat(), date_to=DAY.isoformat(), space_id=space))
        return [(day.count, day.mood) for day in reply.days]

    assert (days(one), days()) == ([(1, 5)], [(2, 3)])


def test_a_summary_reads_one_space_only(spaces, monkeypatch):
    one, two = spaces
    first = write(one)
    second = write(two)

    async def written(question, block):
        yield "A summary [J1]."

    monkeypatch.setattr(llm, "stream_journal", written)

    def used(space="", topic=""):
        reply = history_call("SummarizeJournal", pb.SummarizeJournalRequest(
            user_id=USER, date_from=DAY.isoformat(), date_to=DAY.isoformat(), topic=topic, space_id=space))
        return {entry.id for entry in reply.used}

    for topic in ("", "words"):
        assert used(one, topic) == {first}
        assert used("", topic) == {first, second}


def test_chat_still_sees_every_list_and_entry(spaces):
    """Commands typed in chat are not tied to a space."""

    write(spaces[0])
    tracker_lists.create_list(USER, "Books", "spending", space_id=spaces[0])

    assert "Books" in {item["name"] for item in tracker_lists.existing(USER)}
    assert journal_repo.list_entries(USER)["total"] == 1
