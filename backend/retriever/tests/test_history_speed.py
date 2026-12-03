"""Reading a page of a chat costs a fixed number of database queries, however
many answers it holds. Against a distant database each query is a long trip,
and one per message ran past the time limit (HTTP 504)."""

import pytest
from sqlalchemy import event

import repository
from database import engine

ALICE = "alice-id"
CHAT = "chat-speed-1"


def fill(answers):
    repository.get_or_create_conversation(ALICE, CHAT, "hello")

    for number in range(answers):
        question = repository.add_message(CHAT, "user", f"question {number}")
        repository.add_message(CHAT, "assistant", f"answer {number}", [
            {"id": question, "score": 1, "role": "user", "content": f"question {number}"},
        ])


def queries(action):
    seen = []

    def count(*args):
        seen.append(1)

    event.listen(engine, "before_cursor_execute", count)

    try:
        result = action()
    finally:
        event.remove(engine, "before_cursor_execute", count)

    return len(seen), result


@pytest.mark.parametrize("answers", [2, 20])
def test_a_page_of_messages_needs_few_queries(session_factory, answers):
    fill(answers)

    used, (items, _) = queries(lambda: repository.list_messages(ALICE, CHAT, 40, None))

    assert len(items) == answers * 2
    assert used <= 3  # the chat, its messages, the forgotten sources


def test_forgotten_sources_are_still_left_out(session_factory):
    fill(3)
    items, _ = repository.list_messages(ALICE, CHAT, 40, None)
    question = items[0]["id"]
    repository.set_forgotten(CHAT, [question], True)

    items, _ = repository.list_messages(ALICE, CHAT, 40, None)

    assert [len(item["context"]) for item in items if item["role"] == "assistant"] == [0, 1, 1]
