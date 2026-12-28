"""The counts of the long rate limits, kept in Redis as well as in memory (REDIS_URL; empty = memory only).

In memory alone they are lost at every restart, so a restart would give back every login try and the day's
AI messages. Redis holds only these counts, never anything that must last or that a user wrote:

* a key is an HMAC, so nobody who reads Redis sees an e-mail address, an IP address or a user id;
* every key expires with its window.

Every function answers None when Redis is off, down or slow. The caller then relies on its own count in
memory, so a limit is never switched off. While Redis does not answer, the breaker of `common.resilience`
leaves it alone for a while, so requests do not wait for it one after another.
"""

import hashlib
import hmac
import logging
import os
import threading
import time
import uuid

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from common import resilience

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 0.3  # an answer takes about a millisecond
WARN_EVERY_SECONDS = 60

# One step in Redis, so two requests at the same moment cannot both take the last place. The time is
# Redis's own. Returns {allowed, milliseconds to wait, events in the window}; ARGV[3] is "1" to count one
# event if there is room, "2" to count it in any case and "0" to count nothing.
_SCRIPT = """
local time = redis.call('TIME')
local now = tonumber(time[1]) * 1000 + math.floor(tonumber(time[2]) / 1000)
local most, window, mode = tonumber(ARGV[1]), tonumber(ARGV[2]), ARGV[3]

redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
local count = redis.call('ZCARD', KEYS[1])

if count >= most and mode ~= '2' then
    local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
    return {0, math.max(tonumber(oldest[2]) + window - now, 0), count}
end

if mode ~= '0' then
    redis.call('ZADD', KEYS[1], now, ARGV[4])
    redis.call('PEXPIRE', KEYS[1], window)
end

return {1, 0, count}
"""

_lock = threading.Lock()
_made_for: str | None = None  # the address the client below was made for
_client = None
_script = None
_warned_at = float("-inf")


def _connect(url: str):
    # One new try at once: a connection that was idle for long may have been closed by the other side
    return redis.Redis.from_url(
        url, socket_timeout=TIMEOUT_SECONDS, socket_connect_timeout=TIMEOUT_SECONDS,
        retry=Retry(NoBackoff(), 1), health_check_interval=30,
    )


def forget_client() -> None:
    """Make the client again at the next call (for tests)."""

    global _made_for, _client, _script, _warned_at

    with _lock:
        _made_for = _client = _script = None
        _warned_at = float("-inf")


def _warn(error: Exception) -> None:
    """The kind of error only: its text can hold the address with the password."""

    global _warned_at

    now = time.monotonic()

    if now - _warned_at >= WARN_EVERY_SECONDS:
        _warned_at = now
        logger.warning("Redis did not answer (%s): rate limits are counted in memory only.", type(error).__name__)


def _ready(url: str) -> bool:
    """Whether there is a client for this address. A wrong address is reported once and leaves Redis off."""

    global _made_for, _client, _script

    with _lock:
        if _made_for != url:
            _made_for, _client, _script = url, None, None

            try:
                _client = _connect(url)
                _script = _client.register_script(_SCRIPT)
            except Exception as error:
                _client = None
                logger.error("REDIS_URL cannot be used (%s): rate limits are counted in memory only.", type(error).__name__)

        return _client is not None


def _key(url: str, name: str, key: str) -> str:
    # The address holds the password, so the hash cannot be guessed from a list of e-mail addresses
    return f"limit:{name}:{hmac.new(url.encode(), key.encode(), hashlib.sha256).hexdigest()}"


def _call(op: str, work):
    """Run work(url) against Redis, or answer None when that is not possible."""

    url = os.getenv("REDIS_URL", "").strip()

    if not url or not _ready(url):
        return None

    provider = resilience.provider("redis")
    provider.limit = 0  # no queue: waiting for a free place would take longer than counting in memory

    try:
        with provider.call_sync(op):
            return work(url)
    except resilience.Unavailable:
        return None
    except Exception as error:
        _warn(error)
        return None


def _run(op: str, mode: str, name: str, key: str, most: int, window_seconds: float):
    return _call(op, lambda url: _script(
        keys=[_key(url, name, key)], args=[most, max(1, round(window_seconds * 1000)), mode, uuid.uuid4().hex],
    ))


def allow(name: str, key: str, most: int, window_seconds: float) -> tuple[bool, float] | None:
    """Count one event if there is room: (allowed, seconds to wait)."""

    found = _run("allow", "1", name, key, most, window_seconds)

    return None if found is None else (bool(found[0]), found[1] / 1000)


def check(name: str, key: str, most: int, window_seconds: float) -> tuple[bool, float] | None:
    """Like allow(), but counts nothing."""

    found = _run("check", "0", name, key, most, window_seconds)

    return None if found is None else (bool(found[0]), found[1] / 1000)


def count(name: str, key: str, most: int, window_seconds: float) -> int | None:
    found = _run("count", "0", name, key, most, window_seconds)

    return None if found is None else int(found[2])


def record(name: str, key: str, most: int, window_seconds: float) -> None:
    _run("record", "2", name, key, most, window_seconds)


def reset(name: str, key: str) -> None:
    _call("reset", lambda url: _client.delete(_key(url, name, key)))
