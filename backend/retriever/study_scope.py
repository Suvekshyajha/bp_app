"""Which part of the notes a study question is about, read from the student's own words (no model call).

  - pages ("explain pages 2 and 3")          -> those pages
  - a numbered part ("summarize chapter 3")  -> that part, found by its heading
  - a summary of one topic ("summarize osmosis", "key points of the Calvin cycle") -> the sections with that
    heading, else the normal search
  - everything ("summarize this", "what should I remember for the exam?") -> the whole documents
  - anything else -> None: the normal search

A picker is given to doc_summary.whole_document_context, which calls it with the passages of each document.
"""

import re

import doc_summary

_DOCUMENT = r"(?:doc(?:ument)?s?|notes?|pdfs?|files?|chapters?|lessons?|books?|text)"
_EVERYTHING = re.compile(
    r"(?<!executive )\bsumm?[ae]r(?:y|ies)\b(?! section)|\bsumm?[ae]ri[sz]e\b"
    rf"|\b(?:whole|entire|full|complete)\s+{_DOCUMENT}\b"
    rf"|\ball (?:of )?(?:my|the|these|this)\s+(?:{_DOCUMENT}|pages)\b"
    rf"|\b(?:explain|describe|teach me|go through|cover)\s+(?:this|the|my|these)\s+{_DOCUMENT}\b(?!\s+\d)"
    r"|\b(?:most important|main|key)\s+(?:terms|concepts|topics|points|ideas|things|facts|words)\b"
    r"|\bwhat (?:should|must|do) i (?:need to )?(?:remember|know|revise|study|learn)\b(?! about)"
    r"|\b(?:what|which|list (?:all )?(?:the )?) ?topics\b",
    re.IGNORECASE,
)
# "Make it shorter" is about whatever the question before it was about
_REWORK = re.compile(r"\b(?:shorter|longer|simpler|more detail(?:s|ed)?|bullet points|again|in short)\b", re.IGNORECASE)

_SMALL = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_WORDS = "|".join(_SMALL)


def _number(text: str) -> int:
    return int(text) if text.isdigit() else _SMALL.get(text.lower(), 1)


# ---------- pages ----------

_NUMBERS_OF_PAGES = r"\d{1,4}(?:\s*(?:-|–|to|through|and|&|,)\s*(?:pages?\s+)?\d{1,4})*"
_PAGES = re.compile(rf"\bpages?\s+(?:no\.?\s*|number\s+)?({_NUMBERS_OF_PAGES})", re.IGNORECASE)
_END_PAGES = re.compile(rf"\b(first|last)\s+(?:(\d{{1,2}}|{_WORDS})\s+)?pages?\b", re.IGNORECASE)


def _named_pages(question: str) -> tuple[set[int], int]:
    """The page numbers a question names, and how many pages from the end ("the last two pages")."""

    pages, from_end = set(), 0

    for match in _PAGES.finditer(question):
        before = None

        for sign, number in re.findall(r"(-|–|to|through)?\s*(?:pages?\s+)?(\d+)", match.group(1), re.IGNORECASE):
            number = int(number)
            pages.update(range(before, number) if sign and before is not None else ())
            pages.add(number)
            before = number

    for end, count in _END_PAGES.findall(question):
        if end.lower() == "last":
            from_end = max(from_end, _number(count))
        else:
            pages.update(range(1, _number(count) + 1))

    return pages, from_end


class _Picker:
    """Keeps some passages of each document, and remembers what there was, to know what to do when nothing fits."""

    read = found = False
    everything = False  # nothing fits: read all of it (else: search)

    def __call__(self, items: list[dict]) -> list[dict]:
        self.read = True
        kept = self.keep(items)
        self.found = self.found or bool(kept)

        return kept

    def keep(self, items: list[dict]) -> list[dict]:
        raise NotImplementedError

    def nothing(self) -> str | None:
        """What to tell the student when nothing fits, None to go on another way."""

        return None


class Pages(_Picker):
    def __init__(self, pages: set[int], from_end: int):
        self.pages, self.from_end, self.last = pages, from_end, 0

    def keep(self, items):
        placed = [(item["payload"].get("page") or 0, item) for item in items]
        last = max((page for page, _item in placed), default=0)
        self.last = max(self.last, last)
        starts = {page for page, _item in placed}
        wanted = set()

        for page in self.pages | set(range(max(last - self.from_end, 0) + 1, last + 1)):
            if page in starts:
                wanted.add(page)
            elif 0 < page < last:
                # No passage starts on this page: it is inside the one that started before it
                wanted.add(max((start for start in starts if 0 < start < page), default=page))

        return [item for page, item in placed if page and page in wanted]

    def nothing(self):
        if not self.last:
            return "This document has no page numbers, so I cannot pick out a page. Ask about the topic, or for a summary of the whole document."

        return f"I found no text on that page. The last page with text in your chosen notes is page {self.last}."


# ---------- a numbered part ----------

_KINDS = r"chapter|unit|section|lesson|module|part|topic"
_PART = re.compile(rf"\b({_KINDS})\s+(?:no\.?\s*|number\s+)?(\d+(?:\.\d+)*|{_WORDS})\b", re.IGNORECASE)


class Part(_Picker):
    """From the heading "Chapter 3" (or "3. Cells") up to the next heading of that kind."""

    def __init__(self, kind: str, number: str, told: bool):
        self.name, self.told = f"{kind.lower()} {number}", told
        self.number = number if number[0].isdigit() else str(_number(number))
        depth = self.number.count(".")
        body = rf"(?:{kind}\s+)?(\d+(?:\.\d+){{{depth}}}|{_WORDS})(?!\w|\.\d)"
        self.heading = re.compile(rf"(?:^|>\s*)\W*{body}", re.IGNORECASE)
        # In the text itself only with its word: a line that starts with a number is often a list
        self.line = re.compile(rf"^\W*{kind}\s+(\d+(?:\.\d+){{{depth}}}|{_WORDS})(?!\w|\.\d)", re.IGNORECASE | re.MULTILINE)

    def _numbers(self, text: str, pattern: re.Pattern) -> list[str]:
        return [found if found[0].isdigit() else str(_number(found)) for found in pattern.findall(text)]

    def keep(self, items):
        for field, pattern in (("section_title", self.heading), ("content", self.line)):
            kept, inside = [], False

            for item in items:
                numbers = self._numbers(item["payload"].get(field) or "", pattern)

                if len(set(numbers)) > 2:
                    continue  # a contents list

                if self.number in numbers:
                    inside = True
                elif numbers:
                    inside = False

                if inside:
                    kept.append(item)

            if kept:
                return kept

        return []

    def nothing(self):
        if not self.told:
            return None  # a question about something in it: the search may still find it

        return f"I could not find {self.name} as a heading in your chosen notes. Ask for its pages (for example \"summarize pages 3 to 6\") or name its topic."


# ---------- one topic ----------

_ABOUT = re.compile(
    r"\b(?:summ?[ae]ri[sz]e|summ?[ae]r(?:y|ies)|overview|gist|(?:most important|main|key)\s+"
    r"(?:terms|concepts|topics|points|ideas|things|facts|words|takeaways|findings))\b(.*)",
    re.IGNORECASE | re.DOTALL,
)
# Words after "summarize" that name no topic
_FILLER = frozenset(
    "the this that these those them they its it's his her our your you yours mine and but for from with without into onto "
    "about of on in at as by to all any each every whole entire full complete everything thing things document documents doc "
    "docs note notes pdf pdfs file files chapter chapters lesson lessons book books text texts page pages paper article "
    "material content contents upload uploaded slide slides section sections part parts simple simply easy easily plain "
    "short shortly shorter brief briefly quick quickly long longer detail details detailed clear clearly good better best "
    "nice proper properly language word words sentence sentences line lines paragraph paragraphs point points bullet bullets "
    "list table heading headings english nepali hindi please pls plz thanks give make write want need can could would should "
    "will just only also very more most less much many few some main key important idea ideas term terms concept concepts "
    "topic topics fact facts exam exams test tests study studying revise revision remember learn know understand explain "
    "describe mean means meaning what which how why when where are was were does did has have been being there here now "
    "today tomorrow me my i student students class school teacher summary summarize summarise gist overview covered cover "
    "covers discussed mentioned given say says said example examples step steps one two three four five six seven eight nine ten".split()
)


def _stem(word: str) -> str:
    return word[:5]


class Topic(_Picker):
    """The sections whose heading names the topic. When none does, the search goes on, unless the notes never
    use the words at all: then they were not a topic ("summarize this for my friend")."""

    def __init__(self, words: list[str]):
        self.words, self.everything = [_stem(word) for word in words], True

    def keep(self, items):
        def words_of(text: str) -> set[str]:
            return {_stem(word) for word in re.findall(r"\w+", (text or "").casefold())}

        kept = [item for item in items if set(self.words) <= words_of(item["payload"].get("section_title"))]

        if self.everything and any(words_of(item["payload"]["content"]) & set(self.words) for item in items):
            self.everything = False

        return kept


def _topic(question: str) -> list[str]:
    found = _ABOUT.search(question)
    words = re.findall(r"[^\W\d_]{3,}", found.group(1).casefold()) if found else []

    return [word for word in words if word not in _FILLER]


# ---------- the choice ----------

class Everything(_Picker):
    pass


def _scope(question: str) -> _Picker | None:
    pages, from_end = _named_pages(question)

    if pages or from_end:
        return Pages(pages, from_end)

    everything = bool(_EVERYTHING.search(question) or doc_summary.wants_whole_document(question))
    part = _PART.search(question)

    if part:
        return Part(part.group(1), part.group(2), everything or bool(re.match(r"\W*(?:explain|describe|teach)\b", question, re.IGNORECASE)))

    if not everything:
        return None

    words = _topic(question)

    return Topic(words) if words else Everything()


def scope_of(question: str, earlier: list[tuple[str, str]]) -> _Picker | None:
    """What to read for a question: a picker, Everything, or None for the normal search."""

    for asked in [question, *(asked for asked, _answer in reversed(earlier))]:
        found = _scope(asked)

        if found or not _REWORK.search(asked):
            return found

    return None
