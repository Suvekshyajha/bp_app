"""Deleting or changing a memory from chat, by code."""

import pytest

import chat_actions
import facts_repo
import memory_chat
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import card_of, done_of, tracker  # noqa: F401


@pytest.fixture
def points(monkeypatch):
    """The search points that were removed (no real search index in tests)."""

    gone = []
    monkeypatch.setattr(memory_chat, "delete_fact_points", lambda ids: gone.extend(ids))

    return gone


@pytest.fixture
def editing(monkeypatch):
    """Changing a memory without the embedding model."""

    def apply(user_id, fact_id, text):
        facts_repo.edit_fact(user_id, fact_id, text)

    monkeypatch.setattr(memory_chat, "_apply_edit", apply)


def remember(*texts, user=USER):
    return [facts_repo.create_fact(user, text) for text in texts]


def contents(user=USER):
    return sorted(f["content"] for f in facts_repo.list_facts(user))


def say(message):
    return done_of(ask(message)).answer


@pytest.mark.parametrize("message", [
    "delete my memory about tea", "please remove the memory that I like tea", "forget the fact about tea",
    "erase my memories about tea", "delete all my memories", "forget that I like tea",
    "change my memory about tea to I like coffee", "update the fact that I like tea to I like coffee",
])
def test_messages_that_may_be_about_a_memory(message):
    assert memory_chat.concerns(message, [])


@pytest.mark.parametrize("message", [
    "delete my factory list", "hello", "forget it", "what is a memory?",
    "I need to change my password to 12345", "delete my groceries list",
])
def test_other_talk_is_left_alone(message):
    assert not memory_chat.concerns(message, []) or memory_chat.plan(USER, message.casefold()) is None


def test_a_memory_is_deleted_only_after_yes(tracker, points):  # noqa: F811
    keep, tea = remember("I am vegetarian", "I like tea")

    question = say("delete my memory about tea")

    assert question.startswith('Delete the memory "I like tea"?') and question.endswith(chat_actions.CONFIRM)
    assert contents() == ["I am vegetarian", "I like tea"] and points == []

    assert say("yes") == "Deleted that memory."
    assert contents() == ["I am vegetarian"] and points == [tea["id"]]


def test_no_keeps_it(tracker, points):  # noqa: F811
    remember("I like tea")

    say("delete my memory about tea")

    assert say("no") == chat_actions.KEPT
    assert contents() == ["I like tea"] and points == []


def test_a_memory_changed_since_the_question_is_not_deleted(tracker, points, editing):  # noqa: F811
    (tea,) = remember("I like tea")

    say("delete my memory about tea")
    facts_repo.edit_fact(USER, tea["id"], "I like tea a lot")

    assert say("yes") == chat_actions.CHANGED
    assert contents() == ["I like tea a lot"] and points == []


def test_several_matches_delete_nothing_and_ask_for_more(tracker, points):  # noqa: F811
    remember("I like tea", "I make tea at six")

    reply = say("delete my memory about tea")

    assert reply.startswith("More than one memory fits") and not reply.endswith(chat_actions.CONFIRM)
    assert len(contents()) == 2 and points == []


def test_no_match_deletes_nothing(tracker, points):  # noqa: F811
    remember("I like tea")

    assert say("delete my memory about coffee") == memory_chat.NO_MEMORY
    assert say("delete my memory") == memory_chat.WHICH
    assert contents() == ["I like tea"]


def test_forget_that_needs_exactly_one_match_and_otherwise_is_ordinary_talk(tracker, points):  # noqa: F811
    remember("I like tea")

    assert say("forget that I like tea").endswith(chat_actions.CONFIRM)
    say("no")
    assert not say("forget that, let's talk about the weather").endswith(chat_actions.CONFIRM)
    assert contents() == ["I like tea"]


def test_all_memories_are_deleted_only_after_yes(tracker, points):  # noqa: F811
    one, two = remember("I like tea", "I am vegetarian")

    assert say("delete all my memories").startswith("Delete all 2 of your memories?")
    assert len(contents()) == 2

    assert say("yes") == "Deleted 2 memories."
    assert contents() == [] and sorted(points) == sorted([one["id"], two["id"]])


def test_nothing_to_delete(tracker, points):  # noqa: F811
    assert say("delete all my memories") == "You have no memories."


def test_another_users_memory_is_never_found_or_deleted(tracker, points):  # noqa: F811
    remember("my secret code word is plum", user="someone-else")

    assert say("delete my memory about plum") == memory_chat.NO_MEMORY
    assert contents("someone-else") == ["my secret code word is plum"] and points == []


def test_a_yes_after_a_tracker_question_does_not_touch_memories(tracker, points):  # noqa: F811
    remember("I like tea")

    say("delete all items from groceries")
    say("yes")

    assert contents() == ["I like tea"] and points == []


def test_a_memory_is_changed_at_once_and_marked_as_the_users_own(tracker, editing):  # noqa: F811
    (tea,) = remember("I like tea")

    assert say("change my memory about tea to I like coffee") == 'Done. I changed the memory to "I like coffee".'

    (kept,) = facts_repo.list_facts(USER)
    assert kept["content"] == "I like coffee" and kept["id"] == tea["id"] and kept["user_edited"]


def test_changing_needs_exactly_one_match(tracker, editing):  # noqa: F811
    remember("I like tea", "I make tea at six")

    assert say("change my memory about tea to I like coffee").startswith("More than one memory fits")
    assert say("change my memory about milk to I like coffee") == memory_chat.NO_MEMORY
    assert contents() == ["I like tea", "I make tea at six"]


def test_changing_refuses_an_empty_too_long_or_same_text(tracker, editing):  # noqa: F811
    remember("I like tea")

    assert say("change my memory about tea to " + "x" * 301) == memory_chat.TOO_LONG
    assert say("change my memory about tea to I like tea") == memory_chat.SAME
    assert contents() == ["I like tea"]


def test_a_failed_change_says_so(tracker, monkeypatch):  # noqa: F811
    remember("I like tea")

    def broken(*args):
        raise RuntimeError("search index is down")

    monkeypatch.setattr(memory_chat, "_apply_edit", broken)

    assert say("change my memory about tea to I like coffee") == memory_chat.FAILED


def test_another_users_memory_is_never_changed(tracker, editing):  # noqa: F811
    remember("my secret code word is plum", user="someone-else")

    assert say("change my memory about plum to nothing") == memory_chat.NO_MEMORY
    assert contents("someone-else") == ["my secret code word is plum"]
