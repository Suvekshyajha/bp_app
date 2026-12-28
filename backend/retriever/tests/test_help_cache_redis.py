"""The help answers against a real Redis, set up by our own docker-compose.yml. Skipped without its two addresses:

    HELP_CACHE_TEST_URL        the read-only user of the chat service
    HELP_CACHE_TEST_ADMIN_URL  the user that loads the answers

Never point them at a Redis that is in use: the help indexes in it are made again.
"""

import hashlib
import os

import pytest
import redis

from common import embeddings
import help_answers
import help_cache

URL, ADMIN = os.getenv("HELP_CACHE_TEST_URL", ""), os.getenv("HELP_CACHE_TEST_ADMIN_URL", "")
pytestmark = pytest.mark.skipif(not (URL and ADMIN), reason="no test Redis")
SECRET = "How do I upload the blood sugar report of Zyxwanda Quillfeather?"


def vector(text: str) -> list[float]:
    """Another direction for every text: the same text is at distance 0, others are far."""

    raw = b"".join(hashlib.sha256(f"{n}{text.lower()}".encode()).digest() for n in range(embeddings.DENSE_DIM // 32 + 1))
    return embeddings._normalize([byte - 127.5 for byte in raw[:embeddings.DENSE_DIM]])


@pytest.fixture
def admin(monkeypatch):
    monkeypatch.setenv("HELP_CACHE_URL", URL)
    monkeypatch.setattr(help_cache, "_vector", vector)
    monkeypatch.setattr(help_cache, "_vectors", lambda texts: [vector(text) for text in texts])
    client = redis.Redis.from_url(ADMIN)

    for index in client.execute_command("FT._LIST"):  # answers loaded with real vectors would not be loaded again
        client.execute_command("FT.DROPINDEX", index, "DD")

    help_cache.load(ADMIN)
    return client


def everything(client) -> bytes:
    """Every key and value Redis holds."""

    return b"\n".join(part for key in client.scan_iter("*") for part in (key, client.dump(key), *(
        [item for pair in client.hgetall(key).items() for item in pair] if client.type(key) == b"hash" else []
    )))


def test_a_known_question_is_found_and_another_is_not(admin):
    assert help_cache.answer(help_answers.ENTRIES["upload"].questions[0]) == help_answers.ENTRIES["upload"].answer
    assert help_cache.answer("How do I upload something nobody wrote down?") is None


def test_nothing_a_user_wrote_is_in_redis_afterwards(admin):
    before = everything(admin)
    assert help_answers.may_ask(SECRET)

    help_cache.answer(SECRET)

    after = everything(admin)
    assert after == before
    assert b"Quillfeather" not in after and admin.slowlog_get(100) == []


def test_redis_itself_refuses_the_chat_service_everything_but_the_search(admin):
    chat = redis.Redis.from_url(URL)

    for command in (["SET", "help:x", "1"], ["HSET", f"{help_cache.index_name()}:x", "prompt", "text"], ["GET", "limit:x"], ["KEYS", "*"],
                    ["SCAN", "0"], ["FT.CREATE", "help:y", "SCHEMA", "a", "TEXT"], ["FT.DROPINDEX", help_cache.index_name()], ["EVAL", "return 1", "0"],
                    ["CONFIG", "GET", "*"], ["ACL", "LIST"], ["MONITOR"], ["FLUSHALL"], ["SLOWLOG", "GET"]):
        with pytest.raises(redis.exceptions.NoPermissionError):
            chat.execute_command(*command)

    with pytest.raises(Exception, match="no permissions"):
        help_cache._reader(URL).store("a user's words", "x", vector=vector("x"))


def test_loading_again_changes_nothing_and_a_new_text_replaces_the_old_index(admin, monkeypatch):
    old = help_cache.index_name()
    admin.set("limit:other", "stays")
    assert help_cache.load(ADMIN) == 0

    monkeypatch.setitem(help_answers.ENTRIES, "upload", help_answers.Entry(("How do I upload it now?",), "x"))
    assert help_cache.load(ADMIN) > 0
    assert not list(admin.scan_iter(f"{old}:*"))
    assert admin.get("limit:other") == b"stays"
    admin.delete("limit:other")


def test_a_load_that_was_cut_off_is_done_again(admin):
    admin.delete(next(admin.scan_iter(f"{help_cache.index_name()}:*")))

    assert help_cache.load(ADMIN) > 0
