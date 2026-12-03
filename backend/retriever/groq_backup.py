"""A second Groq key and backup models for when a limit runs out (HTTP 429).

Order: the main key, then the backup key with the same model, then each backup
model. Only a limit switches. A key and model that hit a limit rests for the
time Groq asks. Streams switch only before the first piece: the limit error
comes from create().

Off unless GROQ_FALLBACK_API_KEY or GROQ_FALLBACK_MODELS is set.
"""

import logging
import os
import time
from types import SimpleNamespace

logger = logging.getLogger(__name__)

DEFAULT_REST_SECONDS = 60.0
_now = time.monotonic


def _limited(error: Exception) -> bool:
    return getattr(error, "status_code", None) == 429


def _rest_seconds(error: Exception) -> float:
    headers = getattr(getattr(error, "response", None), "headers", None) or {}

    try:
        return float(headers.get("retry-after", ""))
    except ValueError:
        return DEFAULT_REST_SECONDS


class WithBackup:
    """Looks like the client where the app uses it: chat.completions.create."""

    def __init__(self, primary, backup, models: list[str]):
        self.primary, self.backup, self.models = primary, backup, models
        self._resting: dict[tuple[int, str], float] = {}
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **arguments):
        wanted = arguments["model"]
        clients = [client for client in (self.primary, self.backup) if client is not None]
        choices = [
            (number, client, model)
            for model in [wanted] + [m for m in self.models if m != wanted]
            for number, client in enumerate(clients)
        ]
        ready = [c for c in choices if self._resting.get((c[0], c[2]), 0) <= _now()]
        limit = None

        # All resting: still try the first, so the caller gets Groq's own answer
        for number, client, model in ready or choices[:1]:
            call = {**arguments, "model": model}

            if "gpt-oss" not in model:
                call.pop("reasoning_effort", None)

            try:
                return await client.chat.completions.create(**call)
            except Exception as error:
                if _limited(error):
                    limit = error
                    self._resting[(number, model)] = _now() + _rest_seconds(error)
                    logger.warning("Groq limit: key=%d model=%s", number + 1, model)
                elif (number, model) == (0, wanted):
                    raise
                else:
                    # A broken backup must not hide the others
                    logger.warning(
                        "Backup failed (%s): key=%d model=%s", type(error).__name__, number + 1, model
                    )
                    failure = error

        raise limit or failure


def wrap(client, make):
    """`client` with the backups from the environment, or unchanged when none
    are set. `make(key)` builds the client of the backup key."""

    key = os.getenv("GROQ_FALLBACK_API_KEY", "").strip()
    models = [m.strip() for m in os.getenv("GROQ_FALLBACK_MODELS", "").split(",") if m.strip()]

    if not key and not models:
        return client

    # The client's own retries would wait out the limit before we could switch
    return WithBackup(client.with_options(max_retries=0), make(key) if key else None, models)
