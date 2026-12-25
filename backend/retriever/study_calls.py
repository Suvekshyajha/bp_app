"""One model call of the Study page. A limit (429) is waited out until the run's time is over: a part of the
notes that is dropped because the model was busy would be missing from the guide or quiz without a word.

Nothing that was sent or written is logged.
"""

import asyncio
import logging
import os

import llm
from common import usage

logger = logging.getLogger(__name__)

STUDY_MODEL = os.getenv("STUDY_MODEL") or None
STUDY_TIMEOUT_SECONDS = float(os.getenv("STUDY_TIMEOUT_SECONDS", "60"))
RUN_SECONDS = 110.0             # one request; the orchestrator gives up after STUDY_REQUEST_TIMEOUT_SECONDS (150)
AT_ONCE = 2                     # calls of one run at the same time: more only hit the limit sooner
FIRST_WAIT_SECONDS = 4.0        # when the reply names no time; doubled each try


def client():
    """The model client of the Study page: its own key when the LLM service has one."""

    return llm.study_client or llm.async_client


def run_ends(seconds: float = RUN_SECONDS) -> float:
    return asyncio.get_running_loop().time() + seconds


def _wait_of(error: Exception, tried: int) -> float:
    headers = getattr(getattr(error, "response", None), "headers", None) or {}

    try:
        return max(float(headers.get("retry-after", "")), 0.5)
    except ValueError:
        return FIRST_WAIT_SECONDS * 2 ** tried


async def complete(step: str, system: str, user: str, until: float, temperature: float = 0.3, effort: str = "low") -> str:
    """The model's text. Raises its error: a limit only when waiting would pass `until` (loop time)."""

    model = STUDY_MODEL or llm.GROQ_MODEL
    extra = {"reasoning_effort": effort} if "gpt-oss" in model else {}
    loop, tried = asyncio.get_running_loop(), 0

    while True:
        try:
            response = await asyncio.wait_for(
                client().chat.completions.create(
                    model=model, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    temperature=temperature, **extra,
                ),
                min(STUDY_TIMEOUT_SECONDS, max(until - loop.time(), 1.0)),
            )
        except Exception as error:
            wait = _wait_of(error, tried)

            if getattr(error, "status_code", None) != 429 or loop.time() + wait >= until:
                raise

            logger.info("A %s call waits %.0f s for the model's limit", step, wait)
            await asyncio.sleep(wait)
            tried += 1
            continue

        usage.record(step, getattr(response, "model", None) or model, getattr(response, "usage", None))

        return (response.choices[0].message.content or "").strip()
