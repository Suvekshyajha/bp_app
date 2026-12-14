"""Counting, limiting and cutting off the calls to outside services (common.resilience)."""

import asyncio

import pytest

from common import resilience


class Boom(Exception):
    def __init__(self, status=None):
        super().__init__("boom")
        self.status_code = status


class APITimeoutError(Exception):
    pass


class APIConnectionError(Exception):
    pass


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(resilience, "_now", lambda: now[0])

    return now


@pytest.fixture
def demo(monkeypatch):
    """A provider that opens after 3 failures, rests 30 s and allows 2 calls at once (no waiting)."""

    monkeypatch.setenv("DEMO_BREAKER_FAILURES", "3")
    monkeypatch.setenv("DEMO_BREAKER_COOLDOWN_SECONDS", "30")
    monkeypatch.setenv("DEMO_MAX_CONCURRENT", "2")
    monkeypatch.setenv("DEMO_QUEUE_SECONDS", "0")

    return resilience.provider("demo")


def view(name="demo"):
    return resilience.snapshot()["providers"][name]


def fail(provider, error):
    with pytest.raises(type(error)):
        with provider.call_sync("op"):
            raise error


# ---------- What kind of failure ----------

@pytest.mark.parametrize("error, kind", [
    (Boom(429), "rate_limit"), (Boom(500), "server"), (Boom(503), "server"), (Boom(408), "timeout"),
    (Boom(400), "client"), (Boom(413), "client"), (Boom(401), "client"),
    (TimeoutError(), "timeout"), (APITimeoutError(), "timeout"),
    (ConnectionError(), "connection"), (APIConnectionError(), "connection"),
    (ValueError("x"), "other"), (asyncio.CancelledError(), "cancelled"), (GeneratorExit(), "cancelled"),
    (resilience.CircuitOpen("x", "down"), "refused"), (resilience.ProviderBusy("x", "busy"), "busy"),
])
def test_kind_of(error, kind):
    assert resilience.kind_of(error) == kind


def test_a_refused_call_looks_like_a_503_to_callers_that_read_a_status():
    assert resilience.CircuitOpen("groq", "not answering").status_code == 503
    assert isinstance(resilience.ProviderBusy("groq", "busy"), resilience.Unavailable)


# ---------- The wait between attempts ----------

def test_backoff_is_random_below_the_growing_limit_and_never_over_the_cap():
    for attempt in range(8):
        limit = min(4.0, 0.5 * 2 ** attempt)
        waits = [resilience.backoff(attempt, base=0.5, cap=4.0) for _ in range(200)]

        assert all(0.0 <= wait <= limit for wait in waits)

    assert len({resilience.backoff(3) for _ in range(50)}) > 1  # jitter: not the same wait for everyone


def test_backoff_waits_at_least_what_the_server_asked():
    assert all(resilience.backoff(0, floor=3.0) >= 3.0 for _ in range(50))


def test_retry_after_is_read_from_a_reply_or_an_error():
    reply = type("Reply", (), {"headers": {"retry-after": "7"}})()
    error = type("Error", (Exception,), {})()
    error.response = reply

    assert resilience.retry_after(reply) == 7.0
    assert resilience.retry_after(error) == 7.0
    assert resilience.retry_after(None) == 0.0
    assert resilience.retry_after(type("Reply", (), {"headers": {"retry-after": "soon"}})()) == 0.0
    assert resilience.retry_after(type("Reply", (), {"headers": {"retry-after": "-5"}})()) == 0.0
    assert resilience.retry_after(Boom(500)) == 0.0


# ---------- Counting and timing ----------

def test_a_call_is_counted_and_timed(clock, demo):
    with demo.call_sync("op"):
        clock[0] += 0.3

    stats = view()["ops"]["op"]

    assert stats["calls"] == 1 and stats["outcomes"] == {"ok": 1}
    assert stats["mean_seconds"] == 0.3 and stats["max_seconds"] == 0.3
    assert stats["buckets"][2] == 1 and sum(stats["buckets"]) == 1  # 0.25 < 0.3 <= 0.5
    assert stats["error_rate"] == 0.0


def test_a_failed_call_is_counted_by_kind_and_the_error_goes_on(demo):
    fail(demo, Boom(500))
    fail(demo, Boom(429))
    with demo.call_sync("op"):
        pass

    stats = view()["ops"]["op"]

    assert stats["outcomes"] == {"server": 1, "rate_limit": 1, "ok": 1}
    assert stats["error_rate"] == pytest.approx(0.6667, abs=0.001)


def test_the_status_of_a_reply_that_did_not_raise_counts(demo):
    with demo.call_sync("op") as call:
        call.status(503)

    with demo.call_sync("op") as call:
        call.status(200)

    assert view()["ops"]["op"]["outcomes"] == {"server": 1, "ok": 1}


def test_the_time_to_the_first_piece_of_a_stream_is_kept_apart(clock, demo):
    call = demo.begin_sync("chat")
    clock[0] += 0.2
    call.first_chunk()
    call.first_chunk()  # only the first counts
    clock[0] += 4.0
    call.finish()

    ops = view()["ops"]

    assert ops["chat_first_chunk"]["calls"] == 1 and ops["chat_first_chunk"]["mean_seconds"] == 0.2
    assert ops["chat"]["calls"] == 1 and ops["chat"]["mean_seconds"] == 4.2


def test_a_call_ends_once(demo):
    call = demo.begin_sync("op")
    call.finish()
    call.finish(Boom(500))

    assert view()["ops"]["op"]["outcomes"] == {"ok": 1} and view()["in_flight"] == 0


def test_the_slow_end_shows_in_the_p95(clock, demo):
    for seconds in [0.05] * 19 + [3.0]:
        with demo.call_sync("op"):
            clock[0] += seconds

    assert view()["ops"]["op"]["p95_seconds"] == 0.1

    for _ in range(2):
        with demo.call_sync("op"):
            clock[0] += 3.0

    assert view()["ops"]["op"]["p95_seconds"] == 5.0


def test_a_cancelled_call_is_not_an_error_and_not_trouble(demo):
    with pytest.raises(asyncio.CancelledError):
        with demo.call_sync("op"):
            raise asyncio.CancelledError()

    stats = view()

    assert stats["ops"]["op"]["outcomes"] == {"cancelled": 1} and stats["ops"]["op"]["error_rate"] == 0.0
    assert stats["breaker"]["failures"] == 0 and stats["in_flight"] == 0


def test_a_dropped_stream_gives_its_slot_back(demo):
    demo.begin_sync("chat").abandon()

    assert view()["in_flight"] == 0 and view()["ops"]["chat"]["outcomes"] == {"cancelled": 1}


# ---------- The limit ----------

def test_no_more_than_the_limit_run_at_once_and_the_rest_are_refused_when_there_is_no_waiting(demo):
    first, second = demo.begin_sync("op"), demo.begin_sync("op")

    with pytest.raises(resilience.ProviderBusy):
        demo.begin_sync("op")

    assert view()["in_flight"] == 2 and view()["ops"]["op"]["outcomes"] == {"busy": 1}

    first.finish()
    third = demo.begin_sync("op")  # a slot came free

    third.finish()
    second.finish()
    assert view()["in_flight"] == 0


def test_a_call_waits_for_a_slot_and_goes_on_when_one_comes_free(monkeypatch):
    monkeypatch.setenv("DEMO_MAX_CONCURRENT", "1")
    monkeypatch.setenv("DEMO_QUEUE_SECONDS", "5")

    async def work():
        demo = resilience.provider("demo")
        holder = await demo.begin("op")
        order = []

        async def release():
            await asyncio.sleep(0.05)
            order.append("released")
            holder.finish()

        task = asyncio.ensure_future(release())
        waiting = await demo.begin("op")
        order.append("entered")
        waiting.finish()
        await task

        return order

    assert asyncio.run(work()) == ["released", "entered"]


def test_a_call_that_waits_too_long_is_refused(monkeypatch):
    monkeypatch.setenv("DEMO_MAX_CONCURRENT", "1")
    monkeypatch.setenv("DEMO_QUEUE_SECONDS", "0.05")

    async def work():
        demo = resilience.provider("demo")
        holder = await demo.begin("op")

        try:
            await demo.begin("op")
        except resilience.ProviderBusy as error:
            return error
        finally:
            holder.finish()

    assert isinstance(asyncio.run(work()), resilience.ProviderBusy)


def test_the_limits_come_from_the_environment_with_defaults_per_provider(monkeypatch):
    assert (resilience.provider("groq").limit, resilience.provider("gemini").limit) == (8, 8)
    assert (resilience.provider("cohere").limit, resilience.provider("tavily").limit) == (4, 6)

    resilience.reset()
    monkeypatch.setenv("GROQ_MAX_CONCURRENT", "3")
    monkeypatch.setenv("GEMINI_MAX_CONCURRENT", "lots")

    assert resilience.provider("groq").limit == 3
    assert resilience.provider("gemini").limit == 8  # not a number: the default


# ---------- The breaker ----------

def test_the_breaker_opens_after_failures_in_a_row_and_refuses_at_once(clock, demo):
    for _ in range(3):
        fail(demo, Boom(500))

    assert view()["breaker"]["state"] == "open"

    with pytest.raises(resilience.CircuitOpen) as refused:
        demo.begin_sync("op")

    assert refused.value.retry_after == pytest.approx(30.0)
    assert view()["ops"]["op"]["outcomes"] == {"server": 3, "refused": 1}
    assert view()["in_flight"] == 0


@pytest.mark.parametrize("error", [Boom(500), Boom(502), TimeoutError(), ConnectionError(), APITimeoutError(), APIConnectionError()])
def test_every_sort_of_trouble_counts_toward_opening(demo, error):
    for _ in range(3):
        fail(demo, error)

    assert view()["breaker"]["state"] == "open"


@pytest.mark.parametrize("error", [Boom(429), Boom(400), Boom(413), Boom(401), ValueError("x")])
def test_a_reply_that_shows_the_provider_is_up_never_opens_it(demo, error):
    for _ in range(10):
        fail(demo, error)

    assert view()["breaker"]["state"] == "closed" and view()["breaker"]["failures"] == 0


def test_a_good_call_starts_the_count_again(demo):
    fail(demo, Boom(500))
    fail(demo, Boom(500))
    with demo.call_sync("op"):
        pass
    fail(demo, Boom(500))
    fail(demo, Boom(500))

    assert view()["breaker"]["state"] == "closed"


def test_after_the_rest_one_call_tests_the_provider_and_a_good_answer_closes_the_breaker(clock, demo):
    for _ in range(3):
        fail(demo, Boom(500))

    clock[0] += 31

    assert view()["breaker"]["state"] == "half_open"

    test_call = demo.begin_sync("op")

    with pytest.raises(resilience.CircuitOpen):  # only one test at a time
        demo.begin_sync("op")

    test_call.finish()

    assert view()["breaker"]["state"] == "closed"
    demo.begin_sync("op").finish()


def test_a_failed_test_opens_the_breaker_again_for_a_new_rest(clock, demo):
    for _ in range(3):
        fail(demo, Boom(500))

    clock[0] += 31
    demo.begin_sync("op").finish(Boom(503))

    assert view()["breaker"]["state"] == "open"

    with pytest.raises(resilience.CircuitOpen):
        demo.begin_sync("op")

    clock[0] += 31

    assert view()["breaker"]["state"] == "half_open"


def test_a_cancelled_test_lets_the_next_call_test(clock, demo):
    for _ in range(3):
        fail(demo, Boom(500))

    clock[0] += 31
    demo.begin_sync("op").abandon()
    again = demo.begin_sync("op")  # no CircuitOpen: the test was not decided

    again.finish()
    assert view()["breaker"]["state"] == "closed"


def test_the_switch_turns_the_limit_and_the_breaker_off_but_keeps_counting(monkeypatch):
    monkeypatch.setenv("RESILIENCE_ENABLED", "false")
    monkeypatch.setenv("DEMO_BREAKER_FAILURES", "1")
    monkeypatch.setenv("DEMO_MAX_CONCURRENT", "1")
    demo = resilience.provider("demo")

    for _ in range(5):
        fail(demo, Boom(500))

    held = [demo.begin_sync("op") for _ in range(5)]  # no limit

    assert view()["breaker"]["state"] == "closed" and view()["in_flight"] == 5
    assert view()["ops"]["op"]["outcomes"] == {"server": 5}

    for call in held:
        call.finish()


def test_one_providers_trouble_does_not_touch_another(demo):
    for _ in range(3):
        fail(demo, Boom(500))

    resilience.provider("other").begin_sync("op").finish()

    assert view("demo")["breaker"]["state"] == "open" and view("other")["breaker"]["state"] == "closed"


# ---------- The cache ----------

def test_a_cache_answers_again_what_it_kept_and_counts_hits_and_misses():
    cache = resilience.cache("c", 3, 60.0)

    assert cache.get("a") is None

    cache.put("a", 1)

    assert cache.get("a") == 1 and cache.snapshot() == {"hits": 1, "misses": 1, "size": 1, "limit": 3}


def test_an_entry_expires(clock):
    cache = resilience.cache("c", 3, 60.0)
    cache.put("a", 1)
    clock[0] += 59
    assert cache.get("a") == 1
    clock[0] += 2

    assert cache.get("a") is None and cache.snapshot()["size"] == 0


def test_the_oldest_unused_entry_goes_first():
    cache = resilience.cache("c", 2, 60.0)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.get("a")  # a was used: b is the oldest
    cache.put("c", 3)

    assert cache.get("b") is None and cache.get("a") == 1 and cache.get("c") == 3


def test_a_cache_of_size_zero_keeps_nothing():
    cache = resilience.cache("c", 0, 60.0)
    cache.put("a", 1)

    assert cache.get("a") is None


def test_reset_forgets_providers_and_empties_caches(demo):
    with demo.call_sync("op"):
        pass

    cache = resilience.cache("c", 3, 60.0)
    cache.put("a", 1)
    resilience.reset()

    assert resilience.snapshot()["providers"] == {} and cache.get("a") is None


def test_the_snapshot_has_every_provider_and_cache(demo):
    with demo.call_sync("op"):
        pass

    resilience.cache("c", 3, 60.0)
    seen = resilience.snapshot()

    assert set(seen) == {"providers", "caches"}
    assert set(seen["providers"]["demo"]) == {"limit", "in_flight", "breaker", "ops"}
    assert seen["caches"]["c"]["limit"] == 3
