"""Numbering of continued-chat titles, against a real (throw-away) SQLite file."""

import pytest

import repository
from database import Base, SessionLocal, engine, migrate_schema
from models import Conversation


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()


def start(user_id, chat_id, title):
    """A chat whose title is exactly `title` (made as a first message would)."""

    repository.get_or_create_conversation(user_id, chat_id, title)


def numbered(user_id, wanted):
    with SessionLocal() as db:
        return repository.unique_title(db, user_id, wanted)


def test_a_new_chat_with_the_same_first_message_is_numbered():
    start("u1", "chat-1", "Explain REST API")
    start("u1", "chat-2", "Explain REST API")

    with SessionLocal() as db:
        assert db.get(Conversation, "chat-2").title == "Explain REST API (2)"


def test_capital_letters_do_not_make_a_title_different():
    start("u1", "chat-1", "Hello")
    start("u1", "chat-2", "hello")

    with SessionLocal() as db:
        assert db.get(Conversation, "chat-2").title == "hello (2)"


def test_continuing_gets_2_then_3():
    start("u1", "chat-1", "abc")
    assert numbered("u1", "abc") == "abc (2)"

    start("u1", "chat-2", "abc (2)")
    assert numbered("u1", "abc") == "abc (3)"


def test_no_title_in_use_means_no_suffix():
    assert numbered("u1", "abc") == "abc"


def test_other_users_not_counted():
    start("u1", "chat-1", "abc")

    assert numbered("u2", "abc") == "abc"


def test_gap_is_not_refilled():
    for number, title in enumerate(["abc", "abc (2)", "abc (3)"], start=1):
        start("u1", f"chat-{number}", title)

    with SessionLocal() as db:
        db.query(Conversation).filter(Conversation.id == "chat-2").delete()
        db.commit()

    assert numbered("u1", "abc") == "abc (4)"


def test_long_title_keeps_suffix():
    base = "a" * repository.TITLE_CHARS
    start("u1", "chat-1", base)

    title = numbered("u1", base)

    assert title == base + " (2)"


def test_continuing_a_numbered_title_uses_its_base():
    start("u1", "chat-1", "abc")
    start("u1", "chat-2", "abc (2)")

    assert numbered("u1", repository.base_title("abc (2)")) == "abc (3)"


def test_base_title():
    assert repository.base_title("A (2)") == "A"
    assert repository.base_title("A (x)") == "A (x)"
    assert repository.base_title("A") == "A"
    assert repository.base_title("A (2) (3)") == "A (2)"
