"""Checks in code on what the model wrote for the Study page: whether a text stands in a passage, whether two
questions ask the same thing, and whether a citation points at the passage that says it. They compare words,
not meaning, so they only act when the words are clear.
"""

import re
import unicodedata

import citations


def letters(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum() or unicodedata.category(ch).startswith("M"))


def _long_words(text: str) -> list[str]:
    return [word for word in map(letters, text.split()) if len(word) >= 4]


def support(text: str, passage: str) -> float:
    """The share of the longer words of `text` that stand in `passage`, by their first letters. 1.0 for none."""

    words, known = _long_words(text), letters(passage)

    return sum(word[:5] in known for word in words) / len(words) if words else 1.0


# ---------- repeats ----------

_ASKING = frozenset(
    "what which when where whom whose does that this these those with from into have been being were will would could should "
    "about their there they them than then happen happens following main best describes describe explain example called "
    "important purpose role mean means".split()
)
SAME_QUESTION = 0.6
SAME_ANSWER = 0.3               # enough when the right answer is the same too


def _subject(text: str) -> set[str]:
    found = set()

    for word in map(letters, text.split()):
        if any(ch.isdigit() for ch in word):
            found.add(word)  # whole: "photosystem1" is not "photosystem2"
        elif len(word) >= 4 and word not in _ASKING:
            found.add(word[:5])

    return found


def same_question(one: str, other: str, same_answer: bool = False) -> bool:
    """Whether two questions ask the same thing in other words."""

    if letters(one) == letters(other):
        return True

    a, b = _subject(one), _subject(other)

    return bool(a and b) and len(a & b) / len(a | b) >= (SAME_ANSWER if same_answer else SAME_QUESTION)


# ---------- the passage that proves an answer ----------

_SENTENCE = re.compile(r"[^.!?।\n]+(?:[.!?।]+(?=\s|$)|[.!?।](?=\S)[^.!?।\n]*)*|[.!?।]+", re.UNICODE)
WINDOW = 3                      # sentences


def proof(text: str, passage: str, chunk: str) -> str:
    """`passage`, or the few sentences of `chunk` that state `text` when the passage clearly does not."""

    have = support(text, passage)

    if have >= 0.5:
        return passage

    places = [match.span() for match in _SENTENCE.finditer(chunk) if match.group().strip()]
    windows = [chunk[places[i][0]:places[min(i + WINDOW, len(places)) - 1][1]].strip() for i in range(len(places))]
    best = max(windows, key=lambda window: support(text, window), default=passage)

    return best if support(text, best) >= max(0.6, have + 0.2) else passage


# ---------- citations ----------

_LABELS = re.compile(r"(?:[ \t]*(?:\[|【)\s*C\d+(?:\s*[,;]\s*C\d+)*\s*(?:†[^\]】]*)?(?:\]|】))+")
_STOP = re.compile(r"[.!?।](?=\s)")
CLEAR = 0.6                     # another passage must hold this share of the claim's words
BETTER = 0.25                   # and this much more than the one that was named
MIN_WORDS = 3                   # a shorter claim says too little to judge


def fix_labels(answer: str, passages: list[str]) -> str:
    """The answer with each [C2] that names the wrong passage pointed at the one that states the claim before
    it. A label is changed only when the words are clear, so one on a claim in another language stays."""

    lines, code = [], False

    for line in answer.split("\n"):
        code = code != line.lstrip().startswith("```")
        lines.append(line if code or not citations.has_label(line) else _fix_line(line, passages))

    return "\n".join(lines)


def _fix_line(line: str, passages: list[str]) -> str:
    out, done = [], 0

    for match in _LABELS.finditer(line):
        before = line[done:match.start()].rstrip()
        stops = [stop.end() for stop in _STOP.finditer(before)]
        claim = before[stops[-1]:] if stops else before
        named = list(dict.fromkeys(int(n) for n in re.findall(r"C(\d+)", match.group())))
        out += [line[done:match.start()], _right(match.group(), claim, named, passages)]
        done = match.end()

    return "".join([*out, line[done:]])


def _right(written: str, claim: str, named: list[int], passages: list[str]) -> str:
    if len(_long_words(claim)) < MIN_WORDS or not all(1 <= n <= len(passages) for n in named):
        return written

    scores = [support(claim, passage) for passage in passages]
    together = support(claim, "\n".join(passages[n - 1] for n in named))
    best = max(range(len(passages)), key=scores.__getitem__)

    if scores[best] < CLEAR or scores[best] < together + BETTER:
        return written

    return f" [C{best + 1}]"
