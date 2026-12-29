"""The one connection to Redis (REDIS_URL; empty = off), used by shared_counts.py and login_cache.py.

Redis only ever holds copies and counts that may be lost at any moment. `call` answers None when Redis is off, down
or slow, and every caller has a way to go on without it. While Redis does not answer, the breaker of
`common.resilience` leaves it alone for a while, so requests do not wait for it one after another.
"""

import logging
import os
import threading
import time

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from common import resilience

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 0.3  # an answer takes about a millisecond
WARN_EVERY_SECONDS = 60

_lock = threading.Lock()
_made_for: str | None = None  # the address the client below was made for
_client = None
_warned_at = float("-inf")


def url() -> str:
    return os.getenv("REDIS_URL", "").strip()


def _connect(address: str):
    # One new try at once: a connection that was idle for long may have been closed by the other side
    return redis.Redis.from_url(
        address, socket_timeout=TIMEOUT_SECONDS, socket_connect_timeout=TIMEOUT_SECONDS,
        retry=Retry(NoBackoff(), 1), health_check_interval=30,
    )


def forget_client() -> None:
    """Make the client again at the next call (for tests)."""

    global _made_for, _client, _warned_at

    with _lock:
        _made_for = _client = None
        _warned_at = float("-inf")


def _warn(error: Exception) -> None:
    """The kind of error only: its text can hold the address with the password."""

    global _warned_at

    now = time.monotonic()

    if now - _warned_at >= WARN_EVERY_SECONDS:
        _warned_at = now
        logger.warning("Redis did not answer (%s): going on without it.", type(error).__name__)


def _ready(address: str):
    """The client for this address. A wrong address is reported once and leaves Redis off."""

    global _made_for, _client

    with _lock:
        if _made_for != address:
            _made_for, _client = address, None

            try:
                _client = _connect(address)
            except Exception as error:
                logger.error("REDIS_URL cannot be used (%s): going on without Redis.", type(error).__name__)

        return _client


def call(op: str, work):
    """Run work(client) against Redis, or answer None when that is not possible."""

    address = url()
    client = _ready(address) if address else None

    if client is None:
        return None

    provider = resilience.provider("redis")
    provider.limit = 0  # no queue: waiting for a free place would take longer than going on without

    try:
        with provider.call_sync(op):
            return work(client)
    except resilience.Unavailable:
        return None
    except Exception as error:
        _warn(error)
        return None
