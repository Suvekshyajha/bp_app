"""A finished run as a PDF for a reader who did not run it: the result, the scores, every answer and the corpus.

Made in memory from the run file alone; nothing is fetched and no model writes any of it. All text goes through
_safe(), because ReportLab's Paragraph reads tags, and one of them opens files and addresses.
"""

import io
import re
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, Flowable, Frame, KeepTogether, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.platypus.tableofcontents import TableOfContents

import gate
import runs_io
from report_words import MEANING, NAMES, low_averages, moved_text, verdict_text, weak_of, weak_questions

INK, QUIET, LINE, TINT, BAR, GOOD, FAIR, BAD, PINK = (
    colors.HexColor(one) for one in ("#1f2330", "#5b6172", "#d9dce5", "#f4f5f9", "#4f46a5", "#0f7a5a", "#8a5a00", "#b3261e", "#fbe9e7"))
SIDE = 18 * mm
WIDTH = A4[0] - 2 * SIDE

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=14, textColor=INK, spaceAfter=4)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8.5, leading=11.5, spaceAfter=0)
QUIET_TEXT = ParagraphStyle("quiet", parent=SMALL, textColor=QUIET)
STRONG = ParagraphStyle("strong", parent=SMALL, fontName="Helvetica-Bold")
TINY = ParagraphStyle("tiny", parent=SMALL, fontSize=7.5, leading=9.5)
TINY_HEAD = ParagraphStyle("tinyhead", parent=TINY, fontName="Helvetica-Bold", fontSize=6.2, leading=8)
TITLE = ParagraphStyle("title", parent=BODY, fontName="Helvetica-Bold", fontSize=21, leading=26, spaceAfter=2)
CHAPTER = ParagraphStyle("chapter", parent=BODY, fontName="Helvetica-Bold", fontSize=14, leading=19, spaceBefore=14, spaceAfter=6, keepWithNext=1)
PART = ParagraphStyle("part", parent=CHAPTER, fontSize=11, leading=15, spaceBefore=10, spaceAfter=3)
SECTION = ParagraphStyle("section", parent=PART, fontSize=9.5, leading=13, spaceBefore=6)
LABEL = ParagraphStyle("label", parent=STRONG, textColor=QUIET, spaceBefore=6, spaceAfter=2, keepWithNext=1)
BULLET = ParagraphStyle("bullet", parent=BODY, leftIndent=12, bulletIndent=2)

# The names over narrow columns
SHORT = {
    "faithfulness": "Faithful", "answer_relevancy": "Relevant", "answer_accuracy": "Accurate", "context_precision": "Precision", "context_recall": "Recall",
    "noise_relevant": "Noise, useful", "noise_irrelevant": "Noise, unrelat.", "found": "Found", "cited": "Cited", "says_not_found": "Says none",
}

# The built-in fonts have Western characters only: look-alikes are put back to those, anything else becomes a question mark
_ALIKE = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2212": "-", "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u200b": None, "\u3010": "[", "\u3011": "]", "\u2264": "<=", "\u2265": ">=", "\u2192": "->"})


def _safe(text: str) -> str:
    text = "".join(one for one in text.translate(_ALIKE) if one >= " " or one in "\n\t")

    return escape(text.encode("cp1252", "replace").decode("cp1252"))


def _rich(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", _safe(text))


def _table(rows: list[list], widths: list[float], marked: list[tuple[int, int]] = (), side: float = 5) -> Table:
    style = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE), ("BACKGROUND", (0, 0), (-1, 0), TINT),
        ("LEFTPADDING", (0, 0), (-1, -1), side), ("RIGHTPADDING", (0, 0), (-1, -1), side), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    style += [("BACKGROUND", cell, cell, PINK) for cell in marked]

    return Table(rows, colWidths=widths, repeatRows=1, style=TableStyle(style), hAlign="LEFT")


def _markdown(text: str) -> list[Flowable]:
    """Headings, paragraphs, lists, bold words and tables; other Markdown stays as it was written."""

    found, rows = [], []

    def close_table():
        if rows:
            columns = max(map(len, rows))
            cells = [[Paragraph(_rich(one), STRONG if at == 0 else SMALL) for one in row + [""] * (columns - len(row))] for at, row in enumerate(rows)]
            found.extend([Spacer(1, 3), _table(cells, [WIDTH / columns] * columns), Spacer(1, 6)])
            rows.clear()

    for line in text.splitlines():
        line = line.strip()

        if re.fullmatch(r"\|.*\|", line):
            if not re.fullmatch(r"[|\s:-]+", line):
                rows.append([one.strip() for one in line[1:-1].split("|")])
            continue

        close_table()
        bullet = re.match(r"(?:[-*\u2022]|(\d{1,3}[.)]))\s+(.*)", line)
        heading = re.match(r"#{1,6}\s+(.*)", line)

        if heading:
            found.append(Paragraph(_rich(heading[1]), SECTION))
        elif bullet:
            found.append(Paragraph(_rich(bullet[2]), BULLET, bulletText=bullet[1] or "\u2022"))
        elif line:
            found.append(Paragraph(_rich(line), BODY))

    close_table()

    return found


class _Meter(Flowable):
    """A score as a bar from 0 to 1. One colour for every score: its length is not a verdict."""

    def __init__(self, value: float):
        super().__init__()
        self.value, self.width, self.height = value, 32 * mm, 6

    def wrap(self, *_):
        return self.width, self.height

    def draw(self):
        for share, colour in ((1, LINE), (min(max(self.value, 0), 1), BAR)):
            self.canv.setFillColor(colour)
            self.canv.rect(0, 0, self.width * share, self.height, stroke=0, fill=1)


class _Report(BaseDocTemplate):
    """Puts the chapters into the table of contents and into the reader's side bar."""

    def __init__(self, target, **about):
        super().__init__(target, pagesize=A4, leftMargin=SIDE, rightMargin=SIDE, topMargin=16 * mm, bottomMargin=18 * mm, **about)
        frame = Frame(SIDE, 18 * mm, WIDTH, A4[1] - 34 * mm, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates(PageTemplate(frames=[frame], onPage=self._footer))

    def _footer(self, canvas, _document):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(QUIET)
        canvas.drawString(SIDE, 10 * mm, "InfoMate: answer quality report")
        canvas.drawRightString(A4[0] - SIDE, 10 * mm, f"Page {self.page}")
        canvas.restoreState()

    def afterFlowable(self, flowable):
        level = {"chapter": 0, "part": 1}.get(getattr(getattr(flowable, "style", None), "name", ""))

        if level is None:
            return

        name, words = f"at-{self.seq.nextf('at')}", flowable.getPlainText()
        self.canv.bookmarkPage(name)
        self.canv.addOutlineEntry(words, name, level, closed=level == 0)

        if level == 0:
            self.notify("TOCEntry", (level, escape(words), self.page, name))


def _result(run: dict, before: dict | None, verdict: gate.Verdict) -> list:
    low = low_averages(run)
    head, text = verdict_text(verdict, low)
    colour = BAD if verdict.state == gate.WORSE else FAIR if low or verdict.state == gate.UNMEASURED else GOOD
    box = Table([[Paragraph(head, ParagraphStyle("result", parent=PART, textColor=colour, spaceBefore=0)), Paragraph(_safe(text), BODY)]], colWidths=[48 * mm, WIDTH - 48 * mm])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), TINT), ("LINEBEFORE", (0, 0), (0, -1), 3, colour), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    weak = weak_questions(run)
    facts = [("Questions", f"{len(run['questions'])}, of which {len(run['questions']) - len(weak)} have no weak score"), ("AI judge", run["judge"] or "none"),
             ("Compared with", f"the run of {before['started'][:10]} ({before['id']})" if before else "no earlier run"), ("Run", run["id"])]

    if run["note"].strip():
        facts.append(("Note", run["note"]))

    rows = [[Paragraph(name, STRONG), Paragraph(_safe(value), SMALL)] for name, value in facts]
    table = Table(rows, colWidths=[35 * mm, WIDTH - 35 * mm], style=TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("VALIGN", (0, 0), (-1, -1), "TOP")]))

    return [box, Spacer(1, 8), table]


def _averages(run: dict, before: dict | None) -> Table:
    now, old = gate.means(run), gate.means(before) if before else {}
    rows = [[Paragraph(one, STRONG) for one in ("Measure", "What it asks", "Score", "", "Before", "Change")]]

    for key in runs_io.MEASURES:
        moved = gate.change(key, now[key], old.get(key))
        colour = "" if moved is None or abs(moved) < 0.005 else f' color="{(GOOD if moved > 0 else BAD).hexval().replace("0x", "#")}"'
        rows.append([
            Paragraph(NAMES[key], STRONG), Paragraph(MEANING[key], SMALL), Paragraph("-" if now[key] is None else f"<b>{now[key]:.2f}</b>", SMALL),
            "" if now[key] is None else _Meter(now[key]), Paragraph("-" if old.get(key) is None else f"{old[key]:.2f}", SMALL),
            Paragraph("-" if moved is None else f"<font{colour}>{moved_text(moved)}</font>", SMALL),
        ])

    return _table(rows, [38 * mm, 55 * mm, 14 * mm, 36 * mm, 15 * mm, WIDTH - 158 * mm])


def _overview(run: dict) -> Table:
    keys = runs_io.MEASURES
    rows, marked = [[Paragraph(one, TINY_HEAD) for one in ("", "Question", *(SHORT[key] for key in keys))]], []

    for at, one in enumerate(run["questions"], start=1):
        weak = weak_of(one)
        cells = []

        for column, key in enumerate(keys, start=2):
            score = one["scores"].get(key)
            cells.append(Paragraph("-" if score is None else f"<b>{score:.2f} *</b>" if key in weak else f"{score:.2f}", TINY))
            marked += [(column, at)] if key in weak else []

        rows.append([Paragraph(str(at), TINY), Paragraph(_safe(one["question"]), TINY), *cells])

    return _table(rows, [6 * mm, WIDTH - (6 + 12.4 * len(keys)) * mm, *[12.4 * mm] * len(keys)], marked, side=2.5)


def _scores_line(one: dict) -> str:
    weak = weak_of(one)
    said = [f"<b>{NAMES[key]} {score:.2f} *</b>" if key in weak else f"{NAMES[key]} {score:.2f}" for key in runs_io.MEASURES if (score := one["scores"].get(key)) is not None]

    return " &nbsp;|&nbsp; ".join(said) or "Not scored."


def _question(at: int, one: dict) -> list:
    answer = _markdown(one["answer"]) or [Paragraph("No answer.", BODY)]
    found = ", ".join(dict.fromkeys(part["document"] for part in one["contexts"])) or "The search found nothing."
    head = [Paragraph(f"{at}. {_safe(one['question'])}", PART), Paragraph(_safe(one["kind"]), QUIET_TEXT), Paragraph("The right answer", LABEL), Paragraph(_safe(one["reference"]), BODY)]

    return [KeepTogether([*head, Paragraph("InfoMate's answer", LABEL), answer[0]]), *answer[1:], Paragraph("Scores", LABEL), Paragraph(_scores_line(one), SMALL),
            Paragraph("Documents the search found", LABEL), Paragraph(_safe(found), SMALL), Spacer(1, 8)]


def _corpus(run: dict, corpus: list[Path]) -> list:
    # After a change of the corpus the files here are not the ones of that run
    if run["question_set"].partition("/")[0] != runs_io.question_set_id():
        return [Paragraph("The documents have changed since this run, so they are left out.", BODY)]

    story = [Paragraph(f"The {len(corpus)} documents the questions were asked about. All of them are invented for this test.", BODY)]

    for path in corpus:
        story += [Paragraph(_safe(path.name), PART), *_markdown(path.read_text(encoding="utf-8")), Spacer(1, 10)]

    return story


def make(run: dict, before: dict | None, verdict: gate.Verdict, corpus: list[Path], request: str | None = None) -> bytes:
    started = datetime.fromisoformat(run["started"])
    about = f"Test of {started.day} {started:%B %Y, %H:%M} UTC"
    contents = TableOfContents(levelStyles=[ParagraphStyle("contents", parent=BODY, spaceAfter=0, leading=16)], dotsMinLevel=0)
    weak = weak_questions(run)
    number = {one["id"]: at for at, one in enumerate(run["questions"], start=1)}

    story = [
        Paragraph("Answer quality report", TITLE), Paragraph("How well InfoMate answers questions about documents, scored with Ragas", BODY),
        Paragraph(_safe(about + (f" for {request}" if request else "")), QUIET_TEXT), Spacer(1, 10), *_result(run, before, verdict),
        Paragraph("Contents", SECTION), contents,
        Paragraph("1. Average scores", CHAPTER), _averages(run, before),
        Spacer(1, 3), Paragraph("Every score goes from 0 to 1. A change of + is better and - is worse, also for noise, where a lower score is better.", QUIET_TEXT),
        PageBreak(), Paragraph("2. Answers to read first", CHAPTER),
    ]

    if weak:
        rows = [[Paragraph(one, STRONG) for one in ("No.", "Question", "Weak scores")]]
        rows += [[Paragraph(str(number[one["id"]]), SMALL), Paragraph(_safe(one["question"]), SMALL),
                  Paragraph("<br/>".join(f"{NAMES[key]} <b>{one['scores'][key]:.2f}</b>" for key in weak_of(one)), SMALL)] for one in weak]
        story += [Paragraph("Every answer with a weak score, wrong or invented answers first. Chapter 4 has the full answers under the same numbers.", BODY), _table(rows, [12 * mm, WIDTH - 72 * mm, 60 * mm])]
    else:
        story.append(Paragraph("No answer has a weak score.", BODY))

    story += [
        PageBreak(), Paragraph("3. Scores of every question", CHAPTER), _overview(run), Spacer(1, 3),
        Paragraph("* a weak score: below 0.5, or above 0.5 for noise. A dash means that the score does not fit this kind of question or is missing.", QUIET_TEXT),
        PageBreak(), Paragraph("4. Questions and answers", CHAPTER),
    ]

    for at, one in enumerate(run["questions"], start=1):
        story += _question(at, one)

    story += [PageBreak(), Paragraph("5. The corpus", CHAPTER), *_corpus(run, corpus)]
    made = io.BytesIO()
    _Report(made, title="InfoMate: answer quality report", author="InfoMate", subject=about, lang="en").multiBuild(story)

    return made.getvalue()
