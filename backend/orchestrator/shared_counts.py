"""The counts of the long rate limits, kept in Redis as well as in memory (REDIS_URL; empty = memory only).

In memory alone they are lost at every restart, so a restart would give back every login try and the day's
AI messages. Redis holds only these counts, never anything that must last or that a user wrote:

* a key is an HMAC, so nobody who reads Redis sees an e-mail address, an IP address or a user id;
* every key expires with its window.

Every function answers None when Redis is off, down or slow. The caller then relies on its own count in
memory, so a limit is never switched off.
"""

import hashlib
import hmac
import uuid

import redis_store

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

def _key(name: str, key: str) -> str:
    # The address holds the password, so the hash cannot be guessed from a list of e-mail addresses
    return f"limit:{name}:{hmac.new(redis_store.url().encode(), key.encode(), hashlib.sha256).hexdigest()}"


def _run(op: str, mode: str, name: str, key: str, most: int, window_seconds: float):
    return redis_store.call(op, lambda client: client.register_script(_SCRIPT)(
        keys=[_key(name, key)], args=[most, max(1, round(window_seconds * 1000)), mode, uuid.uuid4().hex],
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
    redis_store.call("reset", lambda client: client.delete(_key(name, key)))
