"""Gemini embeddings: counted, cut off while Gemini is down, retried with jitter, and queries cached."""

import sys
import types

import pytest

from common import embeddings, resilience, settings


class _Vector(list):
    def tolist(self):
        return list(self)


class FakeSparse:
    def embed(self, texts):
        for _ in texts:
            yield types.SimpleNamespace(indices=_Vector([1]), values=_Vector([1.0]))

    def query_embed(self, text):
        yield types.SimpleNamespace(indices=_Vector([1]), values=_Vector([1.0]))


class FakeClient:
    """Answers with the scripted statuses, then with a good vector."""

    def __init__(self, *statuses):
        self.statuses = list(statuses)
        self.requests = 0

    def post(self, path, json, timeout):
        self.requests += 1
        status = self.statuses.pop(0) if self.statuses else 200

        if status != 200:
            return types.SimpleNamespace(status_code=status, headers={}, json=lambda: {})

        values = [3.0, 4.0] + [0.0] * (settings.DENSE_DIM - 2)
        answer = {"embeddings": [{"values": values} for _ in json["requests"]]}

        return types.SimpleNamespace(status_code=200, headers={}, json=lambda: answer)


@pytest.fixture
def gemini(monkeypatch):
    fake_httpx = types.ModuleType("httpx")
    fake_httpx.HTTPError = type("HTTPError", (Exception,), {})
    monkeypatch.setitem(sys.modules, "httpx", fake_httpx)
    monkeypatch.setattr(embeddings, "_sparse", FakeSparse())
    monkeypatch.setattr(embeddings.time, "sleep", lambda seconds: None)

    def use(*statuses):
        fake = FakeClient(*statuses)
        monkeypatch.setattr(embeddings, "_dense", fake)

        return fake

    return use


def seen(name="gemini"):
    return resilience.snapshot()["providers"][name]


# ---------- The cache ----------

def test_the_same_question_is_embedded_once(gemini):
    client = gemini()

    first = embeddings.embed_query("what is my dog called?")
    second = embeddings.embed_query("what is my dog called?")

    assert client.requests == 1 and first == second
    assert embeddings._query_cache.snapshot()["hits"] == 1


def test_another_question_is_embedded_again(gemini):
    client = gemini()

    embeddings.embed_query("one")
    embeddings.embed_query("two")

    assert client.requests == 2


def test_what_a_caller_changes_does_not_change_what_is_kept(gemini):
    gemini()
    first = embeddings.embed_query("question")
    first["dense"][0] = 99.0
    first["sparse"]["indices"].append(7)

    again = embeddings.embed_query("question")

    assert again["dense"][0] != 99.0 and 7 not in again["sparse"]["indices"]


def test_no_question_text_is_kept_in_the_cache(gemini):
    gemini()
    embeddings.embed_query("my secret question")

    assert embeddings._query_cache.snapshot()["size"] == 1
    assert all("secret" not in str(key) for key in embeddings._query_cache._items)


def test_a_cache_of_size_zero_embeds_every_time(gemini, monkeypatch):
    client = gemini()
    monkeypatch.setattr(embeddings._query_cache, "size", 0)

    embeddings.embed_query("same")
    embeddings.embed_query("same")

    assert client.requests == 2


def test_a_failed_embedding_is_not_cached(gemini):
    client = gemini(500, 500)

    with pytest.raises(embeddings.EmbeddingError):
        embeddings.embed_query("question")

    embeddings.embed_query("question")  # Gemini is fine now

    assert client.requests == 3 and embeddings._query_cache.snapshot()["size"] == 1


# ---------- Watching and cutting off ----------

def test_a_call_is_counted_under_gemini(gemini):
    gemini()
    embeddings.embed_query("question")

    assert seen()["ops"]["embed"]["outcomes"] == {"ok": 1}


def test_a_server_error_is_counted_and_retried(gemini):
    client = gemini(503)

    embeddings.embed_query("question")  # the second try works

    assert client.requests == 2 and seen()["ops"]["embed"]["outcomes"] == {"server": 1, "ok": 1}


def test_a_gemini_that_keeps_failing_opens_the_breaker_and_later_calls_do_not_reach_it(gemini, monkeypatch):
    monkeypatch.setenv("GEMINI_BREAKER_FAILURES", "2")
    client = gemini(500, 500, 500, 500)

    with pytest.raises(embeddings.EmbeddingError, match="HTTP 500"):
        embeddings.embed_query("one")

    assert seen()["breaker"]["state"] == "open" and client.requests == 2

    with pytest.raises(embeddings.EmbeddingError, match="not answering"):
        embeddings.embed_query("two")

    assert client.requests == 2  # nothing was sent


def test_a_rate_limit_is_retried_but_does_not_open_the_breaker(gemini, monkeypatch):
    monkeypatch.setenv("GEMINI_BREAKER_FAILURES", "2")
    gemini(429, 429, 429, 429, 429, 429)

    for text in ("a", "b", "c"):
        with pytest.raises(embeddings.EmbeddingError):
            embeddings.embed_query(text)

    assert seen()["breaker"]["state"] == "closed"


def test_a_bad_key_is_not_retried_and_does_not_open_the_breaker(gemini):
    client = gemini(400)

    with pytest.raises(embeddings.EmbeddingError, match="HTTP 400"):
        embeddings.embed_query("question")

    assert client.requests == 1 and seen()["breaker"]["state"] == "closed"


def test_a_busy_gemini_fails_the_call_instead_of_queueing_it(gemini, monkeypatch):
    monkeypatch.setenv("GEMINI_MAX_CONCURRENT", "1")
    monkeypatch.setenv("GEMINI_QUEUE_SECONDS", "0")
    gemini()
    holder = resilience.provider("gemini").begin_sync("embed")

    try:
        with pytest.raises(embeddings.EmbeddingError, match="not answering"):
            embeddings.embed_query("question")
    finally:
        holder.finish()


# ---------- The wait before a retry ----------

def test_the_retry_wait_is_random_and_never_longer_than_the_limit():
    waits = {embeddings._retry_delay(None, 3, 1.0) for _ in range(50)}

    assert max(waits) <= 1.0 and len(waits) > 1


def test_the_retry_wait_follows_what_the_server_asked_up_to_the_limit():
    asked = types.SimpleNamespace(headers={"retry-after": "5"})

    assert embeddings._retry_delay(asked, 0, 60.0) == 5.0
    assert embeddings._retry_delay(asked, 0, 2.0) == 2.0
