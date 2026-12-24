"""When a study card is due next: plain code, the same grades always give the same days.

A card starts due today. After each review the user's grade moves it:
  again: back to tomorrow, the ease falls by 20 (never under 130), reps restart, one lapse more.
  good:  the first success waits 1 day, the second 3, then interval x ease / 100 (at least 1 day more).
  easy:  the first success waits 3 days, the second 7, then interval x ease / 100 x 1.3 (at least 2 days
         more); the ease rises by 15 (never over 350).
No interval passes a year. Days are calendar days: the caller says what "today" is.
"""

import math
from datetime import date, timedelta

GRADES = ("again", "good", "easy")

START_EASE = 250
MIN_EASE = 130
MAX_EASE = 350
MAX_INTERVAL = 365

State = dict  # due_on: date, interval_days: int, ease: int, reps: int, lapses: int


def first_state(today: date) -> State:
    return {"due_on": today, "interval_days": 0, "ease": START_EASE, "reps": 0, "lapses": 0}


def _round(value: float) -> int:
    return math.floor(value + 0.5)  # halves go up, whatever the platform


def next_state(state: State, grade: str, today: date) -> State:
    """The card's state after a review on `today`. The state given is not changed."""

    if grade not in GRADES:
        raise ValueError(f"Unknown grade: {grade!r}")

    interval, ease, reps, lapses = state["interval_days"], state["ease"], state["reps"], state["lapses"]

    if grade == "again":
        interval, ease, reps, lapses = 1, max(MIN_EASE, ease - 20), 0, lapses + 1
    else:
        easy = grade == "easy"
        reps += 1

        if reps == 1:
            interval = 3 if easy else 1
        elif reps == 2:
            interval = 7 if easy else 3
        elif easy:
            interval = max(_round(interval * ease / 100 * 1.3), interval + 2)
        else:
            interval = max(_round(interval * ease / 100), interval + 1)

        if easy:
            ease = min(MAX_EASE, ease + 15)

    interval = min(interval, MAX_INTERVAL)

    return {"due_on": today + timedelta(days=interval), "interval_days": interval, "ease": ease,
            "reps": reps, "lapses": lapses}
