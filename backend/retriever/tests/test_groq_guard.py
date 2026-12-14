"""Every Groq call is counted, limited, retried with jitter and cut off while Groq is down (groq_guard)."""

import asyncio
import gc
import os
import subprocess
import sys
import types

import pytest

import groq_guard
from common import resilience


class Boom(Exception):
    def __init__(self, status=None, retry_after=None):
        super().__init__("boom")
        self.status_code = status
        self.response = types.SimpleNamespace(headers={"retry-after": str(retry_after)}) if retry_after else None


class Stream:
    def __init__(self, *chunks, fail=None):
        self.chunks, self.fail = list(chunks), fail

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.chunks:
            return self.chunks.pop(0)

        if self.fail:
            raise self.fail

        raise StopAsyncIteration


class Inner:
    """Answers each call with the next scripted step: an error is raised, anything else is returned."""

    def __init__(self, *script):
        self.script, self.calls = list(script), []
        self.chat = types.SimpleNamespace(completions=types.SimpleNamespace(create=self.create))

    async def create(self, **arguments):
        self.calls.append(arguments)
        step = self.script.pop(0)

        if isinstance(step, BaseException):
            raise step

        return step


@pytest.fixture
def waits(monkeypatch):
    """No real waiting between attempts; what would have been waited."""

    seen = []

    async def sleep(seconds):
        seen.append(seconds)

    monkeypatch.setattr(groq_guard, "_sleep", sleep)

    return seen


def ask(guarded, **arguments):
    return asyncio.run(guarded.chat.completions.create(model="m", **arguments))


def groq():
    return resilience.snapshot()["providers"]["groq"]


# ---------- The wrapper ----------

def test_arguments_and_the_reply_pass_through_and_the_call_is_counted():
    inner = Inner("answer")
    guarded = groq_guard.wrap(inner)

    assert ask(guarded, messages=[1], temperature=0.3) == "answer"
    assert inner.calls == [{"model": "m", "messages": [1], "temperature": 0.3}]
    assert groq()["ops"]["chat"]["outcomes"] == {"ok": 1} and groq()["in_flight"] == 0


def test_wrapping_twice_or_nothing_changes_nothing():
    guarded = groq_guard.wrap(Inner())

    assert groq_guard.wrap(guarded) is guarded
    assert groq_guard.wrap(None) is None


def test_other_attributes_go_to_the_client_inside():
    inner = Inner()
    inner.marker = 5

    assert groq_guard.wrap(inner).marker == 5


def test_the_retriever_clients_are_guarded():
    # A fresh process: the test setup replaces the clients of the imported llm module with fakes
    code = (
        "import os; os.environ['GROQ_API_KEY'] = 'dummy'; os.environ['GROQ_FALLBACK_API_KEY'] = 'dummy2';"
        "os.environ['CARE_GROQ_API_KEY'] = 'dummy3';"
        "import llm, groq_guard;"
        "ok = all(isinstance(c, groq_guard.Guarded) for c in (llm.async_client, llm.care_client, llm.reader_client));"
        "raise SystemExit(0 if ok else 1)"
    )

    assert subprocess.run([sys.executable, "-c", code], cwd=os.path.dirname(os.path.dirname(__file__))).returncode == 0


def test_a_test_can_replace_create_on_the_wrapper():
    guarded = groq_guard.wrap(Inner())

    async def fake(**arguments):
        return "fake"

    guarded.chat.completions.create = fake

    assert ask(guarded) == "fake"


# ---------- Retrying ----------

def test_a_dropped_connection_is_tried_again_after_a_short_random_wait(waits):
    inner = Inner(ConnectionError("down"), "answer")

    assert ask(groq_guard.wrap(inner)) == "answer"
    assert len(inner.calls) == 2 and len(waits) == 1 and 0.0 <= waits[0] <= 0.5
    assert groq()["ops"]["chat"]["outcomes"] == {"connection": 1, "ok": 1}


def test_a_server_error_is_tried_again_and_the_waits_may_grow(waits):
    inner = Inner(Boom(502), Boom(500), "answer")

    assert ask(groq_guard.wrap(inner)) == "answer"
    assert len(inner.calls) == 3 and 0.0 <= waits[0] <= 0.5 and 0.0 <= waits[1] <= 1.0


def test_it_gives_up_after_the_attempts_and_raises_the_last_error_itself(waits):
    last = Boom(500)
    inner = Inner(Boom(500), Boom(500), last)

    with pytest.raises(Boom) as raised:
        ask(groq_guard.wrap(inner))

    assert raised.value is last and len(inner.calls) == groq_guard.ATTEMPTS == 3 and len(waits) == 2


@pytest.mark.parametrize("error", [Boom(429), Boom(400), Boom(413), Boom(401), Boom(404), ValueError("x")])
def test_what_cannot_pass_is_not_retried_and_reaches_the_caller_as_it_is(waits, error):
    inner = Inner(error)

    with pytest.raises(type(error)) as raised:
        ask(groq_guard.wrap(inner))

    assert raised.value is error and len(inner.calls) == 1 and waits == []


def test_a_request_too_large_still_shows_its_413_so_the_caller_can_send_less():
    error = Boom(413)

    with pytest.raises(Boom) as raised:
        ask(groq_guard.wrap(Inner(error)))

    assert raised.value.status_code == 413


def test_the_wait_is_never_shorter_than_the_server_asked(waits):
    inner = Inner(Boom(503, retry_after=3), "answer")

    ask(groq_guard.wrap(inner))

    assert waits[0] >= 3.0


def test_no_new_attempt_when_the_time_budget_is_used_up(waits, monkeypatch):
    times = iter([0.0, 25.0, 25.0])
    monkeypatch.setattr(groq_guard, "_now", lambda: next(times))
    inner = Inner(Boom(500), "answer")

    with pytest.raises(Boom):
        ask(groq_guard.wrap(inner))

    assert len(inner.calls) == 1 and waits == []


def test_a_cancelled_call_is_never_retried_and_frees_its_slot(waits):
    inner = Inner(asyncio.CancelledError())

    async def work():
        try:
            await groq_guard.wrap(inner).chat.completions.create(model="m")
        except asyncio.CancelledError:
            return "cancelled"

    assert asyncio.run(work()) == "cancelled"
    assert len(inner.calls) == 1 and waits == [] and groq()["in_flight"] == 0
    assert groq()["ops"]["chat"]["outcomes"] == {"cancelled": 1}


# ---------- The breaker ----------

def test_while_groq_keeps_failing_calls_are_refused_at_once(monkeypatch):
    monkeypatch.setenv("GROQ_BREAKER_FAILURES", "2")
    monkeypatch.setattr(groq_guard, "ATTEMPTS", 1)
    inner = Inner(Boom(500), Boom(500), "never reached")
    guarded = groq_guard.wrap(inner)

    for _ in range(2):
        with pytest.raises(Boom):
            ask(guarded)

    with pytest.raises(resilience.CircuitOpen):
        ask(guarded)

    assert len(inner.calls) == 2 and groq()["breaker"]["state"] == "open"


def test_a_rate_limit_does_not_open_the_breaker(monkeypatch):
    monkeypatch.setenv("GROQ_BREAKER_FAILURES", "2")
    guarded = groq_guard.wrap(Inner(*[Boom(429) for _ in range(5)]))

    for _ in range(5):
        with pytest.raises(Boom):
            ask(guarded)

    assert groq()["breaker"]["state"] == "closed"


# ---------- Streams ----------

def test_a_stream_holds_its_slot_until_the_end_and_its_first_piece_is_timed():
    guarded = groq_guard.wrap(Inner(Stream("a", "b")))

    async def work():
        stream = await guarded.chat.completions.create(model="m", stream=True)
        held = groq()["in_flight"]
        pieces = [piece async for piece in stream]

        return held, pieces

    held, pieces = asyncio.run(work())

    assert held == 1 and pieces == ["a", "b"] and groq()["in_flight"] == 0
    assert groq()["ops"]["chat"]["outcomes"] == {"ok": 1}
    assert groq()["ops"]["chat_first_chunk"]["calls"] == 1


def test_a_stream_that_fails_in_the_middle_raises_that_error_and_frees_its_slot():
    broken = Boom(500)
    guarded = groq_guard.wrap(Inner(Stream("a", fail=broken)))

    async def work():
        stream = await guarded.chat.completions.create(model="m", stream=True)

        return [piece async for piece in stream]

    with pytest.raises(Boom) as raised:
        asyncio.run(work())

    assert raised.value is broken and groq()["in_flight"] == 0
    assert groq()["ops"]["chat"]["outcomes"] == {"server": 1}


def test_a_stream_that_is_dropped_before_its_end_gives_its_slot_back():
    guarded = groq_guard.wrap(Inner(Stream("a", "b", "c")))

    async def work():
        stream = await guarded.chat.completions.create(model="m", stream=True)
        await stream.__anext__()
        del stream  # a stopped answer: the generator that read it is closed
        gc.collect()

        return groq()["in_flight"]

    assert asyncio.run(work()) == 0
    assert groq()["ops"]["chat"]["outcomes"] == {"cancelled": 1}


def test_open_streams_count_against_the_limit_and_closing_one_frees_a_place(monkeypatch):
    monkeypatch.setenv("GROQ_MAX_CONCURRENT", "1")
    monkeypatch.setenv("GROQ_QUEUE_SECONDS", "0")
    guarded = groq_guard.wrap(Inner(Stream("a"), Stream("b"), Stream("c")))

    async def work():
        first = await guarded.chat.completions.create(model="m", stream=True)

        with pytest.raises(resilience.ProviderBusy):
            await guarded.chat.completions.create(model="m", stream=True)

        await first.close()
        second = await guarded.chat.completions.create(model="m", stream=True)
        await second.close()

        return groq()["in_flight"]

    assert asyncio.run(work()) == 0


# ---------- A burst ----------

def test_a_burst_never_has_more_calls_at_once_than_the_limit(monkeypatch):
    monkeypatch.setenv("GROQ_MAX_CONCURRENT", "2")
    state = {"running": 0, "peak": 0}

    class Slow:
        def __init__(self):
            self.chat = types.SimpleNamespace(completions=types.SimpleNamespace(create=self.create))

        async def create(self, **arguments):
            state["running"] += 1
            state["peak"] = max(state["peak"], state["running"])
            await asyncio.sleep(0.02)
            state["running"] -= 1

            return "ok"

    guarded = groq_guard.wrap(Slow())

    async def work():
        return await asyncio.gather(*(guarded.chat.completions.create(model="m") for _ in range(6)))

    assert asyncio.run(work()) == ["ok"] * 6
    assert state["peak"] == 2 and groq()["ops"]["chat"]["outcomes"] == {"ok": 6}
