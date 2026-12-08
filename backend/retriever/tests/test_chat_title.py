"""A chat is named by what it is about, not by its first message."""

import asyncio
from types import SimpleNamespace

import pytest

import chat_title
import llm
import repository
from database import Base, SessionLocal, engine, migrate_schema
from models import Conversation


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    migrate_schema()
    monkeypatch.setenv("CHAT_TITLES_ENABLED", "true")


@pytest.fixture
def model(monkeypatch):
    state = {"reply": '"Pokhara trip plan."', "calls": []}

    async def create(**request):
        state["calls"].append(request["messages"])

        if isinstance(state["reply"], Exception):
            raise state["reply"]

        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=state["reply"]))], usage=None)

    monkeypatch.setattr(llm, "async_client", SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))

    return state


def say(chat, text):
    repository.get_or_create_conversation("u1", chat, text)
    repository.add_message(chat, "user", text, None)
    repository.add_message(chat, "assistant", "SECRET ANSWER", None)
    asyncio.run(chat_title.update("u1", chat))


def title(chat):
    with SessionLocal() as db:
        return db.get(Conversation, chat).title


def test_the_chat_is_named_by_the_model_from_the_users_words_only(model):
    say("c1", "can you help me plan a trip to Pokhara")

    assert title("c1") == "Pokhara trip plan"
    assert "SECRET ANSWER" not in str(model["calls"])


def test_it_is_named_once(model):
    say("c1", "can you help me plan a trip to Pokhara")
    say("c1", "what about the food there")

    assert len(model["calls"]) == 1


def test_a_greeting_waits_for_a_real_question(model):
    say("c1", "hi")
    assert title("c1") == "hi" and model["calls"] == []

    say("c1", "plan a trip to Pokhara")
    assert title("c1") == "Pokhara trip plan"


def test_a_repeated_title_is_numbered(model):
    say("c1", "plan a Pokhara trip")
    say("c2", "help with my Pokhara holiday")

    assert title("c2") == "Pokhara trip plan (2)"


@pytest.mark.parametrize("reply", [RuntimeError("down"), "", "a " * 30])
def test_a_failed_or_odd_reply_keeps_the_first_message(model, reply):
    model["reply"] = reply
    say("c1", "plan a trip to Pokhara")

    assert title("c1") == "plan a trip to Pokhara"


def test_a_continued_chat_keeps_its_name(model):
    say("c1", "plan a trip to Pokhara")
    repository.continue_conversation("u1", "c1", "c2", "summary")
    repository.add_message("c2", "user", "and the hotels", None)
    asyncio.run(chat_title.update("u1", "c2"))

    assert title("c2") == "Pokhara trip plan (2)" and len(model["calls"]) == 1
