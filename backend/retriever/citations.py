"""Check the citation labels of an answer in code (no model call).

A label such as [C4] must point at one of the excerpts the answer was written
with. A label with nothing behind it is removed before the answer is saved.
Whether every claim carries a label is not checked: code cannot tell what is
a claim.
"""

import re

_LABEL = re.compile(
    r"(?P<space>[ \t]*)(?P<open>\[|【)(?P<numbers>\s*C\d+(?:\s*[,;]\s*C\d+)*\s*)(?P<rest>(?:†[^\]】]*)?)(?P<close>\]|】)"
)
_ROUND = re.compile(r"(?<!\w)\((C\d+(?:[,;] ?C\d+)*)\)")
# Fenced blocks and `inline code`: a label written there is part of the code
_CODE = re.compile(r"(```.*?(?:```|$)|`[^`\n]*`)", re.DOTALL)


def has_label(answer: str) -> bool:
    """True when the answer names a source somewhere outside code."""

    return any(_LABEL.search(part) for part in _CODE.split(answer)[::2])


def square(answer: str, excerpts: int) -> str:
    """Labels some models write as (C3) in the form the website can open, [C3]. Only numbers of real excerpts, and
    only when nothing else stands in the brackets."""

    def change(match: re.Match) -> str:
        real = all(1 <= int(n) <= excerpts for n in re.findall(r"C(\d+)", match[1]))
        return f"[{match[1]}]" if real else match[0]

    parts = _CODE.split(answer)
    parts[::2] = [_ROUND.sub(change, part) for part in parts[::2]]

    return "".join(parts)


def remove_unreal(answer: str, excerpts: int) -> tuple[str, int]:
    """The answer without labels outside 1..`excerpts`, and how many went."""

    removed = 0

    def check(match: re.Match) -> str:
        nonlocal removed

        numbers = [int(n) for n in re.findall(r"C(\d+)", match["numbers"])]
        real = [n for n in numbers if 1 <= n <= excerpts]

        if len(real) == len(numbers):
            return match[0]

        removed += len(numbers) - len(real)

        if not real:
            return ""

        labels = ", ".join(f"C{n}" for n in real)
        return f"{match['space']}{match['open']}{labels}{match['rest']}{match['close']}"

    parts = _CODE.split(answer)
    # split() with one group: the odd places are the code
    parts[::2] = [_LABEL.sub(check, part) for part in parts[::2]]

    return "".join(parts), removed
