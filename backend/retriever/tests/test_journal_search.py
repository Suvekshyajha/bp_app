"""Finding journal entries by keyword and by topic, and keeping saves and
opens cheap."""

import asyncio
import uuid
from datetime import date

import pytest
from sqlalchemy import event, text

import journal_repo as journal
import journal_search
from database import Base, SessionLocal, engine, migrate_schema

USER, OTHER = "u1", "u2"

# A tiny stand-in for the embedding model: one axis per subject
AXES = {"work": ("proposal", "client", "office", "work"), "garden": ("tomato", "garden", "soil"),
        "health": ("run", "doctor", "gym")}


def vector(words: str) -> list[float]:
    found = [float(any(w in words.lower() for w in group)) for group in AXES.values()]
    return found + [0.0 if any(found) else 1.0]


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()
    journal_search.clear_caches()


@pytest.fixture
def model(monkeypatch):
    calls = {"query": [], "entries": []}

    def embed_query(words):
        calls["query"].append(words)
        return {"dense": vector(words)}

    def embed_messages(texts):
        calls["entries"].append(list(texts))
        return [{"dense": vector(t)} for t in texts]

    monkeypatch.setattr(journal_search.embeddings, "embed_query", embed_query, raising=False)
    monkeypatch.setattr(journal_search.embeddings, "embed_messages", embed_messages, raising=False)
    return calls


def save(title, content="", day=date(2026, 11, 20), user=USER, entry_id=None):
    return journal.save_entry(user, entry_id or str(uuid.uuid4()), title, content, day)


def topic(query, user=USER, **options):
    return asyncio.run(journal_search.search(user, query, **options))


def titles(found):
    return [item["title"] for item in found["items"]]


def test_keyword_search_needs_every_word_in_any_order():
    save("Proposal", "Sent it to the client")
    save("Client lunch", "No documents")

    assert titles(journal.list_entries(USER, query="client proposal")) == ["Proposal"]


def test_topic_search_finds_entries_that_use_other_words(model):
    save("Sent the proposal", "The client liked it")
    save("Tomatoes", "Planted them in new soil")

    found = topic("work")

    assert titles(found) == ["Sent the proposal"]
    assert (found["matched"], found["total"]) == (1, 2)


def test_a_topic_nothing_is_about_gives_nothing(model):
    save("Tomatoes", "garden")

    assert topic("gym")["items"] == []


def test_entries_are_embedded_once_and_again_only_after_a_change(model):
    entry = save("Tomatoes", "garden")
    topic("garden")
    topic("garden")
    assert len(model["entries"]) == 1

    save("Proposal", "client", entry_id=entry["id"])

    assert titles(topic("work")) == ["Proposal"]
    assert len(model["entries"]) == 2


def test_topic_search_respects_dates_and_the_user(model):
    save("Old proposal", day=date(2026, 10, 1))
    save("New proposal", day=date(2026, 11, 20))
    save("Their proposal", user=OTHER)

    assert titles(topic("work", date_from=date(2026, 11, 1))) == ["New proposal"]
    assert all("Their" not in t for batch in model["entries"] for t in batch)


def test_the_search_vector_is_stored_encrypted(model):
    save("Tomatoes", "garden")
    topic("garden")

    with SessionLocal() as db:
        stored = db.execute(text("SELECT vector FROM journal_entries")).scalar()

    assert stored and "1.0" not in stored


def test_a_failing_embedding_service_is_not_reported_as_no_entries(model, monkeypatch):
    save("Tomatoes", "garden")

    def broken(_):
        raise RuntimeError("down")

    monkeypatch.setattr(journal_search.embeddings, "embed_query", broken)

    with pytest.raises(journal_search.SearchUnavailable):
        topic("garden")


def test_saving_never_calls_the_embedding_model(model):
    save("Tomatoes", "garden")

    assert model == {"query": [], "entries": []}


def test_recent_entries_come_with_their_text_but_long_lists_do_not():
    save("Tomatoes", "All of the text")

    assert journal.list_entries(USER, limit=5)["items"][0]["content"] == "All of the text"
    assert "content" not in journal.list_entries(USER, limit=1000)["items"][0]


def test_saving_takes_no_reread_after_writing():
    seen = []
    listener = lambda conn, cursor, statement, *a: seen.append(statement.split()[0])
    event.listen(engine, "before_cursor_execute", listener)

    try:
        save("Quick")
    finally:
        event.remove(engine, "before_cursor_execute", listener)

    assert seen[-1] == "INSERT"


@pytest.mark.parametrize("asked", ["entries about work", "Show me my entries about work", "notes on work", "work"])
def test_filler_around_a_topic_is_ignored(model, asked):
    save("Sent the proposal", "client")
    topic(asked)

    assert model["query"] == ["work"]


def test_keyword_search_and_lists_never_read_the_vectors():
    save("Tomatoes", "garden")
    seen = []
    listener = lambda conn, cursor, statement, *a: seen.append(statement)
    event.listen(engine, "before_cursor_execute", listener)

    try:
        journal.list_entries(USER, query="garden")
        journal.list_entries(USER)
    finally:
        event.remove(engine, "before_cursor_execute", listener)

    assert seen and not any("journal_entries.vector" in s for s in seen)


def test_the_same_topic_is_asked_of_the_model_once(model):
    save("Tomatoes", "garden")

    topic("garden")
    topic("Garden")

    assert model["query"] == ["garden"]


def test_stored_vectors_are_read_once_until_an_entry_changes(model, monkeypatch):
    entry = save("Tomatoes", "garden")
    topic("garden")
    reads = []
    real = journal.read_vectors
    monkeypatch.setattr(journal, "read_vectors", lambda user, ids: reads.append(list(ids)) or real(user, ids))

    topic("garden")
    assert reads == []

    save("Proposal", "client", entry_id=entry["id"])

    assert titles(topic("work")) == ["Proposal"]
    assert reads == [[entry["id"]]]


def test_a_deleted_entry_is_not_found_from_memory(model):
    entry = save("Tomatoes", "garden")
    topic("garden")

    journal.delete_entry(USER, entry["id"])

    assert topic("garden")["items"] == []
