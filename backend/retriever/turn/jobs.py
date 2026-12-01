"""Background work and the one-turn-per-question lock."""

import asyncio

from turn.shared import TurnInProgress

# Embedding is CPU-heavy: never run more than this many at the same time.
# Only embedding and searching hold it, never a whole LLM answer.
MAX_CONCURRENT_JOBS = 4
_jobs = asyncio.Semaphore(MAX_CONCURRENT_JOBS)

# Keeps background tasks alive until they finish
_background: set[asyncio.Task] = set()


def _spawn(coroutine) -> asyncio.Task:
    task = asyncio.create_task(coroutine)
    _background.add(task)
    task.add_done_callback(_background.discard)
    return task


# Questions being answered right now, by (chat id, question id). A second
# request for the same question waits here instead of starting another answer.
# (One process only. With several service processes, use a database lock.)
_running: dict[tuple[str, str], asyncio.Event] = {}
CLAIM_WAIT_SECONDS = 60


async def _claim(key: tuple[str, str]) -> None:
    """Become the only turn running for this question, waiting if needed."""

    loop = asyncio.get_running_loop()
    deadline = loop.time() + CLAIM_WAIT_SECONDS

    while key in _running:
        remaining = deadline - loop.time()

        if remaining <= 0:
            raise TurnInProgress(key[1])

        try:
            await asyncio.wait_for(_running[key].wait(), remaining)
        except asyncio.TimeoutError:
            raise TurnInProgress(key[1])

    # No await between the check above and this line, so two requests
    # can never both get here.
    _running[key] = asyncio.Event()


def _release(key: tuple[str, str]) -> None:
    event = _running.pop(key, None)

    if event is not None:
        event.set()  # wake up whoever was waiting for this question
