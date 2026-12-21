"""Habits and finished books, said in chat and read by code (no model call).

"meditated in Habits", "finished Dune in Books", "add yoga to my habits yesterday". A message counts only when it
names one of the user's habit or reading lists after a preposition ("in Habits"), so "I love books" is just chat.
What is left after the list name, the day word and the filler is taken as the habit or the title, word for word:
nothing is guessed, and the card shows it for the user to correct before anything is saved.
"""

import re
from datetime import date, timedelta

import tracker_parse

KINDS = ("habit", "reading")

_PREPOSITION = r"(?:in|into|to|under|on)"
_EDGE = " \t,.;:!-"
_FILLER = frozenset({
    "i", "ive", "i've", "just", "please", "log", "add", "mark", "marked", "logged", "put", "record", "done", "did", "my",
    "the", "a", "an", "as", "also", "and", "so", "today", "yesterday", "it", "that", "this", "now",
})
_ARTICLES = frozenset({"the", "a", "an"})  # kept at the start of a book title ("The Hobbit")
_READING = ("finished reading", "just finished", "just read", "finished", "completed", "done with", "read")
_DAYS = (("yesterday", 1), ("today", 0))


def how_to_log(target: dict) -> str:
    """What to say when a number was said for a habit or reading list."""

    name = target["name"]

    if target["kind"] == "habit":
        return f'{name} is a habit list. Tell me what you did, for example "meditated in {name}".'

    return f'{name} is a reading list. Tell me the book, for example "finished Dune in {name}".'


def _pattern(name: str) -> re.Pattern:
    return re.compile(rf"(?<!\w){_PREPOSITION}\s+(?:(?:my|the)\s+)?{re.escape(name)}(?:\s+list)?(?!\w)", re.IGNORECASE)


def read(message: str, lists: list[dict], today: date) -> dict | None:
    """{"list", "category", "day", "assumed"} when the message logs something in a habit or reading list, else None."""

    text = " ".join(str(message or "").split())

    if not text or len(text) > tracker_parse.MAX_MESSAGE_CHARS or text.endswith("?"):
        return None

    best: tuple[dict, re.Match] | None = None

    for row in lists:
        if row.get("kind") not in KINDS:
            continue

        found = _pattern(" ".join(str(row["name"]).split())).search(text)

        if found and (best is None or len(row["name"]) > len(best[0]["name"])):
            best = (row, found)

    if best is None:
        return None

    row, found = best
    rest = f"{text[:found.start()]} {text[found.end():]}"
    day, assumed = today, True

    for word, back in _DAYS:
        if re.search(rf"(?<!\w){word}(?!\w)", rest, re.IGNORECASE):
            day, assumed = today - timedelta(days=back), False
            rest = re.sub(rf"(?<!\w){word}(?!\w)", " ", rest, flags=re.IGNORECASE)
            break

    words = rest.split()
    filler = _FILLER if row["kind"] == "habit" else _FILLER - _ARTICLES

    def trim(edge: int) -> None:
        while words and words[edge].casefold().strip(_EDGE) in filler:
            words.pop(edge)

    trim(0)

    if row["kind"] == "reading":
        lowered = " ".join(words).casefold().lstrip(_EDGE)

        for verb in _READING:
            if lowered.startswith(verb + " "):
                words = lowered[len(verb):].split()
                break

        trim(0)

    trim(-1)

    category = tracker_parse.clean_category(" ".join(words).strip(_EDGE))

    # A number means it is a record of the ordinary kind, and a very long title is not read
    if not category or any(char.isdigit() for char in category) or len(" ".join(words).strip(_EDGE)) > tracker_parse.MAX_CATEGORY_CHARS:
        return None

    return {"list": row, "category": category, "day": day, "assumed": assumed}
