"""Help answers: which messages may be looked up, and that every failure means "ordinary chat". No Redis, no key."""

import asyncio

import pytest

import help_answers
import help_cache
import turn
from common import resilience

URL = "redis://help:pw@127.0.0.1:6379/0"


@pytest.fixture
def cache(monkeypatch):
    """The cache is on, and the search answers with what the test puts here."""

    monkeypatch.setenv("HELP_CACHE_URL", URL)
    monkeypatch.setattr(help_cache, "_warned", {})  # it warns once a minute
    monkeypatch.setattr(help_cache, "_vector", lambda text: [0.1])
    found = {"id": "upload", "asked": 0}

    def nearest(url, vector):
        found["asked"] += 1
        if isinstance(found["id"], Exception):
            raise found["id"]
        return found["id"]

    monkeypatch.setattr(help_cache, "_nearest", nearest)
    return found


@pytest.mark.parametrize("message", [
    "How do I upload a document?", "how can i delete a chat", "Where do I find my facts?", "Can I export my journal?",
    "Are my messages encrypted?", "What is a space?", "What file types can I upload?", "Is my data encrypted?",
])
def test_a_question_about_the_app_may_be_looked_up(message):
    assert help_answers.may_ask(message)


@pytest.mark.parametrize("message", [
    "Spent 450 on lunch", "add milk to groceries", "delete my memory about tea", "What did I write in my journal about dad?",
    "How do I cook rice?", "what is osmosis", "How do I upload a file to S3 with Python and boto and then list the objects of the bucket and delete the old ones?" + " x" * 60,
    "How do I set a budget of 5000?", "How do I delete the chat where I talked about my mum who died?",
    "How can I delete my journal, I am so depressed", "How do I send this chat to bob@example.com?", "", "yes",
])
def test_anything_else_never_reaches_the_lookup(message, cache):
    assert not help_answers.may_ask(message)
    assert help_cache.answer(message) is None
    assert cache["asked"] == 0


def test_the_text_comes_from_our_code_not_from_redis(cache):
    assert help_cache.answer("How do I upload a document?") == help_answers.ENTRIES["upload"].answer

    cache["id"] = "<b>something put into Redis by someone else</b>"
    assert help_cache.answer("How do I upload a document?") is None


def test_off_without_an_address(cache, monkeypatch):
    monkeypatch.delenv("HELP_CACHE_URL")

    assert help_cache.answer("How do I upload a document?") is None
    assert cache["asked"] == 0


@pytest.mark.parametrize("url", [
    "redis://:pw@127.0.0.1:6379/0", "redis://default:pw@127.0.0.1:6379/0",  # these users may write
    "redis://help:pw@redis.example.com:6379/0", "redis://help@127.0.0.1:6379/0", "http://help:pw@127.0.0.1", "nonsense",
])
def test_an_unsafe_address_is_refused_and_never_logged(cache, monkeypatch, caplog, url):
    monkeypatch.setenv("HELP_CACHE_URL", url)

    assert help_cache.answer("How do I upload a document?") is None
    assert cache["asked"] == 0
    assert "HELP_CACHE_URL" in caplog.text and url not in caplog.text


def test_an_encrypted_address_on_another_machine_is_fine():
    assert help_cache.problem_with("rediss://help:pw@redis.example.com:6380/0") is None


def test_redis_down_means_ordinary_chat_and_is_soon_left_alone(cache, caplog):
    cache["id"] = ConnectionError("redis://help:pw@127.0.0.1 secret words")

    for _ in range(20):
        assert help_cache.answer("How do I upload a document?") is None

    assert cache["asked"] < 20  # the breaker opened
    assert "secret words" not in caplog.text and "upload a document" not in caplog.text


def test_no_embedding_means_ordinary_chat(cache, monkeypatch):
    def fail(text):
        raise resilience.CircuitOpen("gemini", 1)

    monkeypatch.setattr(help_cache, "_vector", fail)

    assert help_cache.answer("How do I upload a document?") is None


@pytest.mark.parametrize("extra", [{"document_ids": ["d1"]}, {"regenerate": True}, {"web_mode": "always"}])
def test_the_chat_does_not_ask_when_something_else_is_wanted(cache, extra):
    state = {"query": "How do I upload a document?", **extra}

    assert asyncio.run(turn.tracker._help(state)) is None
    assert cache["asked"] == 0


def test_the_chat_answers_in_fixed_text(cache):
    found = asyncio.run(turn.tracker._help({"query": "How do I upload a document?"}))

    assert found == {"tracker": {"kind": "say", "text": help_answers.ENTRIES["upload"].answer}}


def test_the_entries_are_usable():
    questions = [question for entry in help_answers.ENTRIES.values() for question in entry.questions]

    assert len(questions) == len({question.lower() for question in questions})
    for question in questions:
        assert help_answers.may_ask(question), question  # else its own wording would never find it


def test_another_text_or_model_gives_another_index(monkeypatch):
    before = help_cache.index_name()
    monkeypatch.setitem(help_answers.ENTRIES, "upload", help_answers.Entry(("How do I upload it?",), "x"))

    assert help_cache.index_name() != before


def test_the_load_command_reads_the_key_and_says_what_is_wrong(monkeypatch, capsys):
    import dotenv

    from common import embeddings

    read = []
    monkeypatch.setattr(dotenv, "load_dotenv", lambda path: read.append(path.name))
    monkeypatch.setenv("HELP_CACHE_LOAD_URL", "redis://default:hidden@127.0.0.1:6379/0")
    monkeypatch.setattr(help_cache, "load", lambda url: (_ for _ in ()).throw(embeddings.EmbeddingError("HTTP 429")))

    assert help_cache.main() == 1
    assert read == [".env"]
    out = capsys.readouterr().out
    assert "HTTP 429" in out and "hidden" not in out
