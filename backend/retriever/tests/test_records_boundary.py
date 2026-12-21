"""The chat service and the records service are two programs: what each does when the other is away,
and that a save waits for the user's yes."""

import asyncio
from datetime import date

import pytest

import journal_repo
import records_client
import repository
import tracker_repo
import turn
from database import SessionLocal
from models import Message
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_save import decide, logged  # noqa: F401
from test_tracker_turn import card_of, done_of, stored, text_of, tracker  # noqa: F401

DAY = date(2026, 12, 5)


@pytest.fixture
def records_down():
    """The records service cannot be reached; the real one comes back afterwards."""

    real = records_client.ADDRESS
    records_client.configure("127.0.0.1:1")

    yield

    records_client.configure(real)


def messages_in_chat():
    with SessionLocal() as db:
        return db.query(Message).filter(Message.conversation_id == CHAT).count()


# ---------- records away ----------

def test_ordinary_chat_goes_on_while_records_is_away(tracker, records_down):
    calls, _ = tracker

    events = ask("I am vegetarian")

    assert done_of(events).answer == "ok" and calls == []


def test_a_message_about_records_gets_fixed_text_and_nothing_is_saved(tracker, records_down):
    events = ask("Spent 450 inr on lunch")

    assert turn.tracker.RECORDS_DOWN_TEXT in done_of(events).answer
    assert card_of(events) is None and threads() == []


def test_nothing_was_saved_once_records_is_back(tracker):
    real = records_client.ADDRESS
    records_client.configure("127.0.0.1:1")
    try:
        ask("Spent 450 inr on lunch")
    finally:
        records_client.configure(real)

    assert stored() == []


def test_an_approval_while_records_is_away_fails_without_losing_the_card(tracker):
    card = logged(tracker[1])
    real = records_client.ADDRESS
    records_client.configure("127.0.0.1:1")

    try:
        with pytest.raises(records_client.RecordsUnavailable):
            decide(card.thread_id, [{"index": 0, "approve": True}])
    finally:
        records_client.configure(real)

    assert stored() == [] and threads() == [card.thread_id]   # still waiting for the answer

    # records is back: the same card is approved, and once
    assert decide(card.thread_id, [{"index": 0, "approve": True}])["recorded"] == 1
    assert len(stored()) == 1 and threads() == []


# ---------- the pause ----------

def test_nothing_is_in_the_records_service_before_the_user_answers(tracker):
    card = logged(tracker[1])

    assert card is not None and stored() == []
    assert threads() == [card.thread_id]
    assert tracker_repo.totals(USER, date(2000, 1, 1), date(2100, 1, 1)) == []


def test_the_same_approval_twice_saves_one_record(tracker):
    card = logged(tracker[1])

    decide(card.thread_id, [{"index": 0, "approve": True}])

    with pytest.raises(turn.ProposalNotFound):
        decide(card.thread_id, [{"index": 0, "approve": True}])

    assert len(stored()) == 1


def test_declining_saves_nothing_in_the_records_service(tracker):
    card = logged(tracker[1])

    decide(card.thread_id, [{"index": 0, "approve": False}])

    assert stored() == [] and threads() == []


# ---------- messages that are deleted, edited or forgotten ----------

@pytest.fixture
def chat_with_entries(tracker):
    ask("hello")  # makes the chat, with its two real messages
    with SessionLocal() as db:
        first, second = [row.id for row in db.query(Message).filter(Message.conversation_id == CHAT).order_by(Message.created_at)][:2]

    journal_repo.save_from_chat(USER, "j1", "Walk", "went out", DAY, first, CHAT)
    journal_repo.save_from_chat(USER, "j2", "Read", "a book", DAY, second, CHAT)
    journal_repo.save_entry(USER, "j2", "Read", "a book, edited by the user on the page", DAY)

    return first, second


def entry_ids():
    return sorted(item["id"] for item in journal_repo.list_entries(USER, limit=10)["items"])


def test_deleting_a_message_removes_the_entries_made_from_it_but_not_ones_the_user_edited(chat_with_entries):
    repository.delete_messages(CHAT, list(chat_with_entries))

    assert entry_ids() == ["j2"]


def test_forgetting_a_message_removes_its_entries(chat_with_entries):
    repository.set_forgotten(CHAT, [chat_with_entries[0]], True)

    assert entry_ids() == ["j2"]


def test_remembering_a_message_again_does_not_touch_entries(chat_with_entries):
    repository.set_forgotten(CHAT, [chat_with_entries[0]], False)

    assert entry_ids() == ["j1", "j2"]


def test_deleting_the_chat_removes_the_entries_made_in_it(chat_with_entries):
    repository.delete_conversation(USER, CHAT)

    assert entry_ids() == ["j2"]


def test_a_delete_while_records_is_away_changes_nothing_so_it_can_be_sent_again(chat_with_entries):
    before = messages_in_chat()
    real = records_client.ADDRESS
    records_client.configure("127.0.0.1:1")

    try:
        with pytest.raises(records_client.RecordsUnavailable):
            repository.delete_messages(CHAT, [chat_with_entries[0]])
    finally:
        records_client.configure(real)

    assert messages_in_chat() == before and entry_ids() == ["j1", "j2"]

    repository.delete_messages(CHAT, [chat_with_entries[0]])
    assert entry_ids() == ["j2"]
