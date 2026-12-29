"""The long rate limits kept in Redis: they outlive a restart, and a Redis that is down never switches a limit off."""

import logging
import time

import fakeredis
import pytest
import redis

import rate_limit
import redis_store
from common import resilience
from rate_limit import SlidingWindowRateLimiter

URL = "redis://:a-password@127.0.0.1:6379/0"


@pytest.fixture
def store(monkeypatch):
    server = fakeredis.FakeRedis()
    monkeypatch.setenv("REDIS_URL", URL)
    monkeypatch.setattr(redis_store, "_connect", lambda url: server)
    redis_store.forget_client()
    yield server
    redis_store.forget_client()


def limiter(max_events=3, window=60, name="login"):
    return SlidingWindowRateLimiter(max_events, window, shared=name)


def test_a_count_outlives_a_restart(store):
    before = limiter()
    assert [before.allow("u")[0] for _ in range(4)] == [True, True, True, False]

    after = limiter()  # a new process: nothing in memory
    allowed, wait = after.allow("u")

    assert allowed is False
    assert 0 < wait <= 60
    assert after.check("u")[0] is False
    assert after.count("u") == 3


def test_a_blocked_try_is_not_counted_anywhere(store):
    first = limiter(max_events=1)
    first.allow("u")

    second = limiter(max_events=1)
    for _ in range(5):
        assert second.allow("u")[0] is False

    assert second.count("u") == 1
    assert not second._events.get("u")


def test_the_window_slides(store):
    short = limiter(max_events=1, window=0.2)
    assert short.allow("u")[0] is True
    assert short.allow("u")[0] is False
    time.sleep(0.25)
    assert short.allow("u")[0] is True


def test_reset_and_record_reach_redis(store):
    one = limiter(max_events=2)
    one.record("u")
    one.record("u")
    assert limiter(max_events=2).check("u")[0] is False

    one.reset("u")
    assert limiter(max_events=2).check("u") == (True, 0.0)


def test_limits_and_people_do_not_share_a_count(store):
    limiter(max_events=1, name="login").allow("u")

    assert limiter(max_events=1, name="login").allow("someone else")[0] is True
    assert limiter(max_events=1, name="signup").allow("u")[0] is True


def test_no_address_or_email_is_stored_and_every_key_expires(store):
    limiter().allow("person@example.com|203.0.113.7")

    keys = store.keys("*")
    assert len(keys) == 1
    assert b"person" not in keys[0] and b"203" not in keys[0]
    assert all(b"person" not in member for member in store.zrange(keys[0], 0, -1))
    assert 0 < store.pttl(keys[0]) <= 60_000


class Down:
    def __init__(self, error):
        self.error, self.calls = error, 0

    def register_script(self, _):
        def run(**_):
            self.calls += 1
            raise self.error
        return run

    def delete(self, *_):
        self.calls += 1
        raise self.error


@pytest.mark.parametrize("error", [redis.ConnectionError("x"), redis.TimeoutError("x"), redis.ResponseError("x")])
def test_without_redis_the_limit_still_holds(monkeypatch, error):
    monkeypatch.setenv("REDIS_URL", URL)
    monkeypatch.setattr(redis_store, "_connect", lambda url: Down(error))
    redis_store.forget_client()

    one = limiter()
    assert [one.allow("u")[0] for _ in range(4)] == [True, True, True, False]
    assert one.count("u") == 3
    one.reset("u")
    assert one.allow("u")[0] is True


def test_counts_made_with_redis_still_hold_when_it_goes_down(store, monkeypatch):
    one = limiter()
    for _ in range(3):
        one.allow("u")

    monkeypatch.setattr(redis_store, "_connect", lambda url: Down(redis.ConnectionError("x")))
    redis_store.forget_client()

    assert one.allow("u")[0] is False


def test_a_redis_that_is_down_is_left_alone_for_a_while(monkeypatch):
    down = Down(redis.TimeoutError("x"))
    monkeypatch.setenv("REDIS_URL", URL)
    monkeypatch.setattr(redis_store, "_connect", lambda url: down)
    redis_store.forget_client()

    one = limiter(max_events=1000)
    for _ in range(50):
        one.allow("u")

    assert down.calls <= resilience.DEFAULT_BREAKER_FAILURES


def test_the_password_and_the_user_never_reach_the_log(monkeypatch, caplog):
    monkeypatch.setenv("REDIS_URL", URL)
    monkeypatch.setattr(redis_store, "_connect", lambda url: Down(redis.ConnectionError(f"cannot reach {URL}")))
    redis_store.forget_client()

    with caplog.at_level(logging.DEBUG):
        limiter().allow("person@example.com")

    assert "ConnectionError" in caplog.text
    assert "a-password" not in caplog.text and "person@" not in caplog.text


def test_a_wrong_address_does_not_stop_the_app(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "not an address")
    redis_store.forget_client()

    assert limiter().allow("u")[0] is True


def test_without_an_address_redis_is_never_used(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setattr(redis_store, "_connect", lambda url: pytest.fail("Redis was used"))
    redis_store.forget_client()

    assert limiter().allow("u")[0] is True


# Shorter ones that are shared too: each of these requests costs an AI call or an upload
COSTLY = {
    "chat_limiter", "doc_upload_limiter", "journal_summary_limiter", "spending_types_limiter", "memory_search_limiter",
    "ai_write_limiter", "study_ask_limiter",
}


def test_every_long_or_costly_limit_is_shared_under_its_own_name():
    limits = {name: one for name, one in vars(rate_limit).items() if isinstance(one, SlidingWindowRateLimiter)}
    long = {name for name, one in limits.items() if one.window_seconds > 60}
    shared = {name: one.shared for name, one in limits.items() if one.shared}

    assert set(shared) == long | COSTLY
    assert len(set(shared.values())) == len(shared)
