"""The numbers a user wrote, as digits, in words or with a size word:
"450", "four hundred", "1.2k", "2 lakh 50 thousand"."""

import re
from decimal import Decimal

_ONES = {word: value for value, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen".split(), start=1)}
_TENS = {word: value * 10 for value, word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)}
_SCALES = {
    "k": 10**3, "thousand": 10**3, "lakh": 10**5, "lakhs": 10**5, "lac": 10**5, "lacs": 10**5,
    "million": 10**6, "cr": 10**7, "crore": 10**7, "crores": 10**7, "billion": 10**9,
}
# Digits glued to letters ("mp3") are not amounts, except "5k", money ("150rs") and "5km", "40kg", "25min"
_TOKEN = re.compile(
    r"(?:(?<![\w.])|(?<=\brs)|(?<=\brs\.)|(?<=\binr))"
    r"(?P<digits>\d[\d,]*(?:\.\d+)?)(?:(?=(?:k|rs|inr|usd|rupees|km|kms|kg|min|mins)(?!\w))|(?!\w))"
    r"|(?P<word>[a-z]+)"
)
# "5 m" may be metres and "5 b" anything: such a number is left out
_UNCLEAR_SIZE = re.compile(r"\s*[mb]\b")
# "ran 5k", "a 10k run": a distance, never five thousand
_DISTANCE_BEFORE = re.compile(r"\b(?:ran|run|walk(?:ed)?|jog(?:ged)?|cycled?|swam|swim|biked?|rode)\s+(?:(?:a|an|about|for)\s+)?$")
_DISTANCE_AFTER = re.compile(r"\s*(?:run|walk|jog|race|ride|swim)\b")


def _tokens(text: str) -> list[tuple]:
    """(kind, value, start, end) for each word or number."""

    found = []

    for match in _TOKEN.finditer(text):
        word, digits = match["word"], match["digits"]

        if digits:
            kind, value = "digits", Decimal(digits.replace(",", ""))
        elif word in _ONES:
            kind, value = "ones", _ONES[word]
        elif word in _TENS:
            kind, value = "tens", _TENS[word]
        elif word == "hundred":
            kind, value = "hundred", 100
        elif word in _SCALES:
            kind, value = "scale", _SCALES[word]
        else:
            kind, value = word, None

        found.append((kind, value, match.start(), match.end()))

    return found


def spans(message: str) -> list[tuple[Decimal, int, int]]:
    """(value, start, end) of every number in the lower-cased message."""

    text = (message or "").lower()
    tokens = _tokens(text)
    found = []
    i = 0

    def kind(at: int, previous: int | None = None) -> str | None:
        """The token's kind; None when something else than a space or hyphen comes before it."""

        if at >= len(tokens):
            return None

        if previous is not None and text[tokens[previous][3]:tokens[at][2]].strip(" -"):
            return None

        return tokens[at][0]

    def under_hundred(at: int, previous: int | None) -> tuple[int | None, int]:
        first = kind(at, previous)

        if first == "ones":
            return tokens[at][1], at + 1

        if first == "tens":
            if kind(at + 1, at) == "ones" and tokens[at + 1][1] < 10:
                return tokens[at][1] + tokens[at + 1][1], at + 2

            return tokens[at][1], at + 1

        return None, at

    def group(at: int, previous: int | None):
        """A number below the next size word: "450", "fifteen hundred and five"."""

        first = kind(at, previous)

        if first == "digits":
            value, end = tokens[at][1], at + 1
        elif first in ("a", "an") and kind(at + 1, at) in ("hundred", "scale"):
            value, end = 1, at + 1
        else:
            value, end = under_hundred(at, previous)

        if value is None:
            return None, at

        if kind(end, end - 1) == "hundred":
            value, end = value * 100, end + 1
            joined = end + 1 if kind(end, end - 1) == "and" else end
            rest, after = under_hundred(joined, joined - 1)

            if rest is not None:
                value, end = value + rest, after

        return value, end

    while i < len(tokens):
        value, end = group(i, None)

        if value is None:
            i += 1
            continue

        total, last_scale, wrong_order = Decimal(0), None, False

        while kind(end, end - 1) == "scale":
            scale = tokens[end][1]

            if last_scale is not None and scale >= last_scale:
                wrong_order, end = True, end + 1
                break

            total, last_scale, end = total + Decimal(value) * scale, scale, end + 1
            value = 0
            joined = end + 1 if kind(end, end - 1) == "and" else end
            rest, after = group(joined, joined - 1)

            if rest is None:
                # "two thousand million": a size straight after a size is not understood
                if kind(end, end - 1) == "scale":
                    wrong_order, end = True, end + 1

                break

            value, end = rest, after

        start, stop = tokens[i][2], tokens[end - 1][3]
        distance = text[tokens[end - 1][2]:stop] == "k" and (
            _DISTANCE_BEFORE.search(text[:start]) or _DISTANCE_AFTER.match(text, stop)
        )

        if not (wrong_order or distance or _UNCLEAR_SIZE.match(text, stop)):
            found.append((total + Decimal(value), start, stop))

        i = end

    return found