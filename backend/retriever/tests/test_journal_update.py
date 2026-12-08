"""Changing a journal entry from chat: proposed on a card, saved only if approved."""

import asyncio
import uuid
from datetime import date
from types import SimpleNamespace

import pytest

import journal_repo
import journal_update
import llm
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import card_of, done_of, tracker  # noqa: F401
from turn import resolve_facts


@pytest.fixture
def entry(tracker, monkeypatch):  # noqa: F811
    async def create(**request):
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Felt great. Had momo."))], usage=None)

    monkeypatch.setattr(llm, "async_client", SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    entry_id = str(uuid.uuid4())
    journal_repo.save_from_chat(USER, entry_id, "My day", "Felt good.", date(2026, 12, 1), "m1", CHAT)

    return entry_id


@pytest.mark.parametrize("message", [
    "update my journal entry: also had momo", "change my journal to say I felt great",
    "add that I had momo to my journal entry", "can you edit that entry, I felt great",
])
def test_requests_to_change_are_seen(message):
    assert journal_update.asks_to_change(message)


@pytest.mark.parametrize("message", ["add this to my journal: had momo", "what is in my journal", "update my lunch to 500"])
def test_other_messages_are_not(message):
    assert not journal_update.asks_to_change(message)


def test_the_change_is_saved_only_after_approval(entry):
    card = card_of(ask("update my journal entry: also had momo"))

    assert [(i["kind"], i["op"], i["previous"], i["text"]) for i in card.items] == [
        ("journal", "update", "Felt good.", "Felt great. Had momo."),
    ]
    assert journal_repo.get_entry(USER, entry)["content"] == "Felt good."

    asyncio.run(resolve_facts(USER, card.thread_id, [{"index": 0, "approve": True}]))

    assert journal_repo.get_entry(USER, entry)["content"] == "Felt great. Had momo."


def test_a_deleted_entry_is_not_brought_back(entry):
    card = card_of(ask("update my journal entry: also had momo"))
    journal_repo.delete_entry(USER, entry)

    asyncio.run(resolve_facts(USER, card.thread_id, [{"index": 0, "approve": True}]))

    with pytest.raises(journal_repo.EntryNotFound):
        journal_repo.get_entry(USER, entry)


def test_with_no_entry_it_says_so(tracker):  # noqa: F811
    assert done_of(ask("update my journal entry: had momo")).answer == journal_update.NOTHING


@pytest.mark.parametrize("reply", [
    "<entry>\nFelt great.\n</entry>", "<entry> Felt great. <entry>", "Updated:\n<entry>Felt great.</entry>",
])
def test_the_markers_never_reach_the_entry(reply):
    assert journal_update.entry_text(reply) == "Felt great."


@pytest.mark.parametrize("message", [
    "can yo change the time to 12 pm", "move the meeting to 3:30pm", "reschedule my appointment to 11 am",
])
def test_a_time_change_updates_the_entry_with_a_time(entry, message):
    meeting = str(uuid.uuid4())
    journal_repo.save_from_chat(USER, meeting, "Meeting", "Meeting at 12:45 PM.", date(2026, 12, 2), "m2", "another-chat")

    card = card_of(ask(message))

    assert card.items[0]["previous"] == "Meeting at 12:45 PM."


def test_a_time_change_with_nothing_to_change_is_said_plainly(tracker):  # noqa: F811
    assert done_of(ask("change the time to 12 pm")).answer == journal_update.NO_PLAN
