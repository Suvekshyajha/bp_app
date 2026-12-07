"""Mood (1 to 5), the user's own tags, and which days have entries."""

import asyncio
import uuid
from datetime import date

import grpc
import pytest
from sqlalchemy import text

import chat_pb2
import chat_pb2_grpc
import journal_repo as journal
import journal_search
import llm
from database import Base, SessionLocal, engine, migrate_schema
from main import HistoryServicer
from turn import journal as journal_turn

USER, OTHER = "u1", "u2"


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()


def save(title="Title", content="Body", day=date(2026, 11, 20), user=USER, mood=0, tags=None):
    return journal.save_entry(user, str(uuid.uuid4()), title, content, day, mood, tags)


def test_mood_and_tags_come_back_when_the_entry_is_opened_and_listed():
    entry = save("Run", "Ran by the river.", mood=4, tags=["Health", "#Running"])

    assert journal.get_entry(USER, entry["id"])["mood"] == 4
    assert journal.get_entry(USER, entry["id"])["tags"] == ["health", "running"]
    item = journal.list_entries(USER)["items"][0]
    assert (item["mood"], item["tags"]) == (4, ["health", "running"])


def test_an_entry_without_mood_or_tags_has_none():
    entry = save()

    assert journal.get_entry(USER, entry["id"])["mood"] == 0
    assert journal.get_entry(USER, entry["id"])["tags"] == []


def test_saving_again_changes_or_clears_them():
    entry = save(mood=2, tags=["a"])
    journal.save_entry(USER, entry["id"], "Title", "Body", date(2026, 11, 20), 5, ["b", "c"])
    assert journal.get_entry(USER, entry["id"])["mood"] == 5
    assert journal.get_entry(USER, entry["id"])["tags"] == ["b", "c"]

    journal.save_entry(USER, entry["id"], "Title", "Body", date(2026, 11, 20))
    assert journal.get_entry(USER, entry["id"])["mood"] == 0
    assert journal.get_entry(USER, entry["id"])["tags"] == []


def test_tags_are_tidied_and_repeats_dropped():
    assert journal.clean_tags(["  Work  Trip ", "work trip", "#Home", "", "   "]) == ["work trip", "home"]


@pytest.mark.parametrize("tags", [["a", "b", "c", "d", "e", "f"], ["x" * 31]])
def test_too_many_or_too_long_tags_are_refused(tags):
    with pytest.raises(journal.InvalidEntry):
        save(tags=tags)


@pytest.mark.parametrize("mood", [6, -1])
def test_a_mood_outside_one_to_five_is_refused(mood):
    with pytest.raises(journal.InvalidEntry):
        save(mood=mood)


def test_mood_and_tags_are_encrypted_in_the_database():
    save(mood=3, tags=["secretlabel"])

    with SessionLocal() as db:
        row = db.execute(text("SELECT mood, tags FROM journal_entries")).one()

    assert "secretlabel" not in row[1]
    assert row[0] != "3"


def test_the_list_can_be_narrowed_by_mood_by_tag_and_by_words():
    save("Run", "Morning run.", mood=5, tags=["health"])
    save("Work", "Long meeting.", mood=2, tags=["work"])
    save("Walk", "Evening walk.", mood=5, tags=["health", "family"])
    save("Theirs", "Not mine.", user=OTHER, mood=5, tags=["health"])

    titles = lambda **o: sorted(i["title"] for i in journal.list_entries(USER, limit=50, **o)["items"])

    assert titles(mood=5) == ["Run", "Walk"]
    assert titles(tag="health") == ["Run", "Walk"]
    assert titles(tag="#Family") == ["Walk"]
    assert titles(mood=5, tag="work") == []
    assert titles(mood=5, query="evening") == ["Walk"]
    found = journal.list_entries(USER, limit=1, mood=5)
    assert (len(found["items"]), found["matched"], found["total"]) == (1, 2, 3)


def test_days_count_entries_and_average_the_mood_without_reading_text():
    save(day=date(2026, 11, 20), mood=4)
    save(day=date(2026, 11, 20), mood=2)
    save(day=date(2026, 11, 20))  # no mood: left out of the average
    save(day=date(2026, 11, 22))
    save(day=date(2026, 10, 1), mood=5)  # outside the range
    save(day=date(2026, 11, 21), user=OTHER, mood=5)

    days = journal.day_summaries(USER, date(2026, 11, 1), date(2026, 11, 30))

    assert days == [
        {"entry_date": date(2026, 11, 20), "count": 3, "mood": 3.0},
        {"entry_date": date(2026, 11, 22), "count": 1, "mood": 0.0},
    ]


def test_the_model_is_told_the_mood_and_tags_the_user_chose(monkeypatch):
    seen = []

    async def stream(question, block):
        seen.append(block)
        yield "ok"

    monkeypatch.setattr(llm, "stream_journal", stream)
    save("Run", "Morning run.", mood=4, tags=["health"])

    asyncio.run(journal_turn.summarize(USER, date_from=date(2026, 11, 1), date_to=date(2026, 11, 30)))

    assert "(mood 4/5)" in seen[0] and "(tags: health)" in seen[0]


def test_the_service_saves_mood_and_tags_and_lists_days_over_grpc(monkeypatch):
    monkeypatch.setattr(journal_search, "index_later", lambda user_id: None)  # no embedding model here

    async def run():
        server = grpc.aio.server()
        chat_pb2_grpc.add_HistoryServiceServicer_to_server(HistoryServicer(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()

        try:
            async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
                stub = chat_pb2_grpc.HistoryServiceStub(channel)
                entry_id = str(uuid.uuid4())

                saved = await stub.SaveJournal(chat_pb2.JournalEntry(
                    user_id=USER, id=entry_id, title="Run", content="Ran.", entry_date="2026-11-20",
                    mood=4, tags=["health"]))
                assert (saved.mood, list(saved.tags)) == (4, ["health"])

                found = await stub.ListJournal(chat_pb2.ListJournalRequest(user_id=USER, mood=4, tag="health"))
                assert [e.title for e in found.entries] == ["Run"]
                assert not (await stub.ListJournal(chat_pb2.ListJournalRequest(user_id=USER, mood=1))).entries

                days = await stub.JournalDays(chat_pb2.JournalDaysRequest(
                    user_id=USER, date_from="2026-11-01", date_to="2026-11-30"))
                assert [(d.entry_date, d.count, d.mood) for d in days.days] == [("2026-11-20", 1, 4.0)]

                for bad in (
                    stub.SaveJournal(chat_pb2.JournalEntry(
                        user_id=USER, id=entry_id, title="x", entry_date="2026-11-20", mood=9)),
                    stub.JournalDays(chat_pb2.JournalDaysRequest(user_id=USER, date_from="soon", date_to="2026-11-30")),
                    stub.JournalDays(chat_pb2.JournalDaysRequest(user_id="", date_from="2026-11-01", date_to="2026-11-30")),
                ):
                    with pytest.raises(grpc.aio.AioRpcError) as error:
                        await bad
                    assert error.value.code() == grpc.StatusCode.INVALID_ARGUMENT
        finally:
            await server.stop(None)

    asyncio.run(run())
