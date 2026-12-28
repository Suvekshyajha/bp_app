"""What the app does by itself, once a minute: reminders and recurring expenses that are due.

Each job claims its work in the records service first, where one UPDATE decides who gets it, so running it twice (a
restart, two processes) does nothing twice. A job that fails is logged and tried again at the next minute.
"""

import asyncio
import logging

import records_client
import recurring
import reminders

logger = logging.getLogger(__name__)

EVERY_SECONDS = 60
JOBS = {"reminders": reminders.send_due, "recurring expenses": recurring.add_due}

_task: asyncio.Task | None = None


async def step() -> None:
    for name, job in JOBS.items():
        try:
            done = await job()
        except (records_client.RecordsDown, records_client.RecordsRefused):
            logger.warning("Timed work: the records service is not available, %s wait", name)
        except Exception:
            logger.exception("Timed work failed: %s", name)
        else:
            if done:
                logger.info("Timed work: %d %s", done, name)


async def _work() -> None:
    while True:
        await step()
        await asyncio.sleep(EVERY_SECONDS)


def start() -> None:
    global _task
    _task = asyncio.create_task(_work())


async def stop() -> None:
    global _task

    if _task is not None:
        _task.cancel()
        await asyncio.gather(_task, return_exceptions=True)
        _task = None
