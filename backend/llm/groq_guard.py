"""Every Groq call goes through here, so Groq can be watched and cannot be flooded.

Looks like the client where the app uses it: `chat.completions.create`. Each call is

* counted and timed under the provider "groq" (and, for a stream, the time to its first piece);
* held to `GROQ_MAX_CONCURRENT` at once: a burst waits (up to `GROQ_QUEUE_SECONDS`) instead of all
  reaching Groq's rate limit together;
* retried, with a random wait that grows each time, when the failure may pass (no connection, a 5xx
  reply, a timeout), at most `GROQ_ATTEMPTS` times and only while `GROQ_RETRY_BUDGET_SECONDS` allow;
* refused at once while Groq keeps failing (`common.resilience.CircuitOpen`), so a Groq outage does not
  pile up open streams.

A 429 is not retried here: the backup key and models (`groq_backup.py`) answer it, inside one attempt.
A 413 or any other 4xx goes to the caller as it is. A stream holds its slot until it ends, is dropped or
fails; once text has started it is never retried.
"""

import asyncio
import logging
import os
import time
import weakref
from types import SimpleNamespace

from common import resilience

logger = logging.getLogger(__name__)

PROVIDER = "groq"
ATTEMPTS = max(int(os.getenv("GROQ_ATTEMPTS", "3") or 3), 1)
RETRY_BUDGET_SECONDS = float(os.getenv("GROQ_RETRY_BUDGET_SECONDS", "20") or 20)
RETRY_KINDS = frozenset({"connection", "server", "timeout"})

_sleep = asyncio.sleep  # tests replace these
_now = time.monotonic


class GuardedStream:
    """The stream of a reply. Frees its slot when it ends, when it fails, and when it is dropped."""

    def __init__(self, stream, call):
        self._stream = stream
        self._call = call
        self._seen = False
        # A stopped answer drops the stream without closing it: the slot must still come back
        weakref.finalize(self, call.abandon).atexit = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            chunk = await self._stream.__anext__()
        except StopAsyncIteration:
            self._call.finish()
            raise
        except BaseException as error:
            self._call.finish(error)
            raise

        if not self._seen:
            self._seen = True
            self._call.first_chunk()

        return chunk

    async def close(self):
        try:
            close = getattr(self._stream, "close", None)

            if close is not None:
                await close()
        finally:
            self._call.abandon()

    def __getattr__(self, name):
        if name in ("_stream", "_call"):
            raise AttributeError(name)

        return getattr(self._stream, name)


class Guarded:
    def __init__(self, inner):
        self._inner = inner
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def __getattr__(self, name):
        if name == "_inner":
            raise AttributeError(name)

        return getattr(self._inner, name)

    async def _create(self, **arguments):
        started = _now()
        attempt = 0

        while True:
            call = await resilience.provider(PROVIDER).begin("chat")

            try:
                result = await self._inner.chat.completions.create(**arguments)
            except BaseException as error:
                call.finish(error)

                wait = resilience.backoff(attempt, base=0.5, cap=4.0, floor=resilience.retry_after(error))

                if not isinstance(error, Exception) or not self._again(error, attempt, started, wait):
                    raise

                logger.warning(
                    "Groq call failed (%s); trying again in %.1f s", type(error).__name__, wait,
                )
                attempt += 1
                await _sleep(wait)
                continue

            if arguments.get("stream"):
                return GuardedStream(result, call)

            call.finish()

            return result

    @staticmethod
    def _again(error: Exception, attempt: int, started: float, wait: float) -> bool:
        if attempt + 1 >= ATTEMPTS or resilience.kind_of(error) not in RETRY_KINDS:
            return False

        # No new attempt when waiting for it would use up the budget
        return _now() - started + wait < RETRY_BUDGET_SECONDS


def wrap(client):
    """`client` counted, limited and protected. Already wrapped, or None, comes back unchanged."""

    if client is None or isinstance(client, Guarded):
        return client

    return Guarded(client)
