"""Continuing a long chat in a new one, against a real (throw-away) SQLite
file with the summarizer replaced by a fake."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest

import repository
import summary
from database import Base, SessionLocal, engine, migrate_schema
from models import Conversation, Message

USER = "u1"
OLD = "chat-old"


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()


@pytest.fixture
def summarizer(monkeypatch):
    calls = []

    async def fake(previous, folded):
        calls.append({"previous": previous, "folded": [m["content"] for m in folded]})
        return "SUMMARY " + "|".join(m["content"] for m in folded)

    monkeypatch.setattr(summary, "_ask_summarizer", fake)
    return calls


def make_chat(chat_id=OLD, title="Explain REST API", user=USER, texts=("q1", "a1", "q2", "a2")):
    repository.get_or_create_conversation(user, chat_id, title)
    ids = []

    for number, text in enumerate(texts):
        role = "user" if number % 2 == 0 else "assistant"
        ids.append(repository.add_message(chat_id, role, text, None))

    return ids


def row(chat_id):
    with SessionLocal() as db:
        found = db.get(Conversation, chat_id)
        return None if found is None else {
            "title": found.title,
            "from": found.continued_from,
            "to": found.continued_to,
            "carried": found.carried_summary,
            "version": found.carried_version,
        }


def do_continue(chat_id=OLD, new_id="chat-new", user=USER):
    text = asyncio.run(summary.build_carried_summary(chat_id))
    return repository.continue_conversation(user, chat_id, new_id, text)


def test_continue_creates_titled_chat(summarizer):
    make_chat()

    new_id, title = do_continue()

    assert (new_id, title) == ("chat-new", "Explain REST API (2)")
    assert row("chat-new")["from"] == OLD
    assert row(OLD)["to"] == "chat-new"
    assert row("chat-new")["carried"].startswith("SUMMARY")

    make_chat("chat-x", "another chat")

    with SessionLocal() as db:  # as a chat that was itself numbered
        db.get(Conversation, "chat-x").title = "Explain REST API (2)"
        db.commit()

    new_id, title = repository.continue_conversation(USER, "chat-x", "chat-third", "s")

    assert title == "Explain REST API (3)"


def test_continue_twice_returns_same_chat(summarizer):
    make_chat()
    first = do_continue()
    calls_before = len(summarizer)

    assert repository.existing_continuation(USER, OLD) == first
    assert repository.continue_conversation(USER, OLD, "another", "ignored") == first
    assert len(summarizer) == calls_before

    with SessionLocal() as db:
        assert db.query(Conversation).count() == 2


def test_wrong_user_refused(summarizer):
    make_chat()

    with pytest.raises(repository.ConversationNotFound):
        repository.existing_continuation("u2", OLD)

    with pytest.raises(repository.ConversationNotFound):
        repository.continue_conversation("u2", OLD, "chat-new", "s")

    assert row("chat-new") is None


def test_forgotten_messages_not_in_summarizer_input(summarizer):
    ids = make_chat()
    repository.set_forgotten(OLD, [ids[0], ids[1]], True)

    asyncio.run(summary.build_carried_summary(OLD))

    assert summarizer[0]["folded"] == ["q2", "a2"]


def test_summary_failure_creates_nothing(monkeypatch):
    make_chat()

    async def broken(previous, folded):
        raise RuntimeError("model down")

    monkeypatch.setattr(summary, "_ask_summarizer", broken)

    with pytest.raises(summary.SummaryError):
        asyncio.run(summary.build_carried_summary(OLD))

    assert row(OLD)["to"] is None
    assert row("chat-new") is None


def test_empty_summary_is_a_failure(monkeypatch):
    make_chat()

    async def empty(previous, folded):
        return "   "

    monkeypatch.setattr(summary, "_ask_summarizer", empty)

    with pytest.raises(summary.SummaryError):
        asyncio.run(summary.build_carried_summary(OLD))


def test_concurrent_continue_one_chat(summarizer):
    make_chat()

    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(
            lambda n: repository.continue_conversation(USER, OLD, f"new-{n}", "s"),
            range(5),
        ))

    assert len({result[0] for result in results}) == 1

    with SessionLocal() as db:
        assert db.query(Conversation).count() == 2


def test_forget_after_continue_clears_then_refreshes_carried_summary(summarizer):
    ids = make_chat()
    do_continue()
    before = row("chat-new")["version"]

    repository.set_forgotten(OLD, [ids[0], ids[1]], True)

    # Never left stale: cleared in the same transaction as the forget
    assert row("chat-new")["carried"] is None
    assert row("chat-new")["version"] > before

    asyncio.run(summary.refresh_carried(OLD))

    refreshed = row("chat-new")["carried"]
    assert refreshed == "SUMMARY q2|a2"
    assert "q1" not in refreshed


def test_failed_refresh_leaves_the_summary_cleared(summarizer, monkeypatch):
    ids = make_chat()
    do_continue()
    repository.set_forgotten(OLD, [ids[0], ids[1]], True)

    async def broken(previous, folded):
        raise RuntimeError("model down")

    monkeypatch.setattr(summary, "_ask_summarizer", broken)

    assert asyncio.run(summary.refresh_carried(OLD)) is False
    assert row("chat-new")["carried"] is None


def test_a_refresh_started_before_another_change_is_refused(summarizer):
    ids = make_chat()
    do_continue()
    repository.set_forgotten(OLD, [ids[0], ids[1]], True)
    state = repository.carried_state(OLD)

    # Another forget lands while the summary is being made
    repository.set_forgotten(OLD, [ids[2], ids[3]], True)

    assert repository.save_carried(state["new_id"], state["version"], "stale text") is False
    assert row("chat-new")["carried"] is None


def test_deleting_edit_path_also_clears(summarizer):
    ids = make_chat()
    do_continue()

    repository.delete_messages(OLD, [ids[3]])

    assert row("chat-new")["carried"] is None


def test_delete_old_chat_keeps_new_chat_but_clears_the_summary(summarizer):
    make_chat()
    do_continue()

    repository.delete_conversation(USER, OLD)

    kept = row("chat-new")
    assert kept is not None
    assert kept["from"] is None
    assert kept["carried"] is None


def test_delete_new_chat_lets_the_old_one_continue_again(summarizer):
    make_chat()
    do_continue()

    repository.delete_conversation(USER, "chat-new")

    assert row(OLD)["to"] is None
    assert repository.existing_continuation(USER, OLD) is None


def test_load_carried_summary(summarizer):
    make_chat()
    do_continue()

    assert repository.load_carried_summary("chat-new").startswith("SUMMARY")
    assert repository.load_carried_summary(OLD) == ""
    assert repository.load_carried_summary("missing") == ""


# ---------- the carried summary reaches the answer ----------

def test_load_history_returns_the_carried_summary(summarizer):
    import turn

    make_chat()
    do_continue()

    state = asyncio.run(turn.memory.node_load_history({"conversation_id": "chat-new"}))

    assert state["carried_summary"].startswith("SUMMARY")

    plain = asyncio.run(turn.memory.node_load_history({"conversation_id": OLD}))

    assert plain["carried_summary"] == ""


def test_the_answer_gets_the_carried_summary_only_when_there_is_one(monkeypatch):
    import turn

    calls = []

    async def stream(query, context, history=None, **kwargs):
        calls.append(kwargs)
        yield "ok"

    async def nothing(*args, **kwargs):
        return None

    monkeypatch.setattr(turn.answer, "stream_response", stream)
    monkeypatch.setattr(turn.memory, "store_message", lambda **kw: kw.get("message_id"))
    monkeypatch.setattr(turn.memory, "_retrieve", lambda *a, **k: _empty())
    monkeypatch.setattr(summary, "update_summary", nothing)

    async def run(chat_id):
        async for _ in turn.run_turn(USER, chat_id, "next"):
            pass
        while turn.jobs._background:
            await asyncio.gather(*list(turn.jobs._background), return_exceptions=True)
            # gather of finished tasks does not yield: let them leave the set
            await asyncio.sleep(0)

    make_chat("plain", "Plain")
    repository.get_or_create_conversation(USER, "carrying", "Carrying")

    with SessionLocal() as db:
        db.get(Conversation, "carrying").carried_summary = "FROM BEFORE"
        db.commit()

    asyncio.run(run("plain"))
    asyncio.run(run("carrying"))

    assert "carried_summary" not in calls[0]
    assert calls[1]["carried_summary"] == "FROM BEFORE"


async def _empty():
    return []
