"""Token use of the model calls, per step and model.

Counts only: never a prompt, a reply, or anything about the user. Each call
writes one log line with the running totals of this process (they start again
at every restart).
"""

import logging
import threading

logger = logging.getLogger(__name__)

_totals: dict[tuple[str, str], dict[str, int]] = {}
_lock = threading.Lock()  # ingestion records from threads


def record(step: str, model: str, spent) -> None:
    """Add the `usage` object of one reply. A reply without one is ignored."""

    prompt = getattr(spent, "prompt_tokens", None)
    completion = getattr(spent, "completion_tokens", None)

    if not isinstance(prompt, int) or not isinstance(completion, int):
        return

    with _lock:
        total = _totals.setdefault((step, model), {"calls": 0, "prompt": 0, "completion": 0})
        total["calls"] += 1
        total["prompt"] += prompt
        total["completion"] += completion
        calls, all_prompt, all_completion = total["calls"], total["prompt"], total["completion"]

    logger.info(
        "tokens step=%s model=%s prompt=%d completion=%d calls=%d total_prompt=%d total_completion=%d",
        step, model, prompt, completion, calls, all_prompt, all_completion,
    )


def totals() -> dict[tuple[str, str], dict[str, int]]:
    with _lock:
        return {key: dict(value) for key, value in _totals.items()}


def reset() -> None:
    with _lock:
        _totals.clear()
