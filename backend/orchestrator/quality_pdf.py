"""The report of a quality run (quality_report.py) as a PDF. Made in memory; nothing is written to disk or fetched."""

import io
import re
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from quality_report import NAMES, lower_is_better
from quality_runs import MEASURES

INK, QUIET, LINE, TINT, BAR = (colors.HexColor(one) for one in ("#1f2330", "#5b6172", "#d9dce5", "#f4f5f9", "#4f46a5"))
WIDTH = A4[0] - 36 * mm

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=14, textColor=INK, spaceAfter=4)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, leading=11, spaceAfter=0)
QUIET_TEXT = ParagraphStyle("quiet", parent=SMALL, textColor=QUIET)
HEAD_CELL = ParagraphStyle("cell", parent=SMALL, fontName="Helvetica-Bold")
TITLE = ParagraphStyle("title", parent=BODY, fontName="Helvetica-Bold", fontSize=20, leading=25, spaceAfter=4)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=13.5, leading=18, spaceBefore=14, spaceAfter=6)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=11, leading=15, spaceBefore=10, spaceAfter=4)
TINY = ParagraphStyle("tiny", parent=SMALL, fontSize=7.5, leading=9.5)
TINY_HEAD = ParagraphStyle("tinyhead", parent=TINY, fontName="Helvetica-Bold", fontSize=6.2, leading=8)
LABEL = ParagraphStyle("label", parent=SMALL, fontName="Helvetica-Bold", spaceBefore=6, spaceAfter=2, textColor=QUIET)
BULLET = ParagraphStyle("bullet", parent=BODY, leftIndent=12, bulletIndent=2)

ASKED = {"correct": "Is it correct?", "grounded": "Does it stick to the documents?", "relevant": "Does it answer the question?", "found": "Did the search find what was needed?"}

# The PDF's built-in fonts have Western characters only: the look-alikes that models like to write are put back to
# those, and anything else becomes a question mark
_ALIKE = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2212": "-", "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u200b": None, "\u3010": "[", "\u3011": "]", "\u2264": "<=", "\u2265": ">=", "\u2192": "->"})


def _safe(text: str) -> str:
    """Text for a Paragraph, which reads tags (one of them opens files and addresses): nothing here may be a tag."""

    text = "".join(one for one in text.translate(_ALIKE) if one >= " " or one in "\n\t")

    return escape(text.encode("cp1252", "replace").decode("cp1252"))


def _markdown(text: str) -> list[Paragraph]:
    """An answer's paragraphs, lists and bold words; other Markdown stays as it was written."""

    found = []

    for line in text.splitlines():
        bullet = re.match(r"\s*(?:[-*•]|(\d{1,3}[.)]))\s+(.*)", line)
        heading = re.match(r"#{1,6}\s+(.*)", line)
        words = bullet[2] if bullet else heading[1] if heading else line.strip()

        if not words.strip():
            continue

        safe = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", _safe(words))
        found.append(Paragraph(safe, BULLET, bulletText=bullet[1] or "\u2022") if bullet else Paragraph(f"<b>{_safe(words)}</b>" if heading else safe, BODY))

    return found or [Paragraph("No answer.", BODY)]


def _score(value: float | None) -> str:
    return "Not scored" if value is None else f"{value:.2f}"


class _Meter(Flowable):
    """A score as a bar from 0 to 1. One colour for every score: its length is not a verdict."""

    def __init__(self, value: float):
        super().__init__()
        self.value, self.width, self.height = value, 30 * mm, 6

    def wrap(self, *_):
        return self.width, self.height

    def draw(self):
        self.canv.setFillColor(LINE)
        self.canv.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        self.canv.setFillColor(BAR)
        self.canv.rect(0, 0, self.width * min(max(self.value, 0), 1), self.height, stroke=0, fill=1)


def _table(rows: list[list], widths: list[float], marked: list[tuple[int, int]] = (), side: float = 5) -> Table:
    style = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE), ("BACKGROUND", (0, 0), (-1, 0), TINT),
        ("LEFTPADDING", (0, 0), (-1, -1), side), ("RIGHTPADDING", (0, 0), (-1, -1), side), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    style += [("BACKGROUND", (column, row), (column, row), TINT) for column, row in marked]

    return Table(rows, colWidths=widths, repeatRows=1, style=TableStyle(style))


def _better(key: str) -> str:
    return "Lower" if lower_is_better(key) else "Higher"


def _averages(report: dict) -> Table:
    rows = [[Paragraph(one, HEAD_CELL) for one in ("Measure", "What it asks", "Average", "", "Better", "Scored")]]

    for key in report["measures"]:
        name, about = NAMES[key]
        mean, scored = report["means"][key]["mean"], report["means"][key]["scored"]
        rows.append([
            Paragraph(name, HEAD_CELL), Paragraph(about, SMALL), Paragraph(f"<b>{_score(mean)}</b>", SMALL), "" if mean is None else _Meter(mean),
            Paragraph(_better(key), SMALL), Paragraph(f"{scored} of {len(report['questions'])}", SMALL),
        ])

    return _table(rows, [35 * mm, 50 * mm, 17 * mm, 34 * mm, 17 * mm, WIDTH - 153 * mm])


# The names over narrow columns
SHORT = {
    "faithfulness": "Faithful", "answer_relevancy": "Relevant", "answer_accuracy": "Accurate", "context_precision": "Precision", "context_recall": "Recall",
    "noise_relevant": "Noise, useful", "noise_irrelevant": "Noise, unrelat.", "found": "Found", "cited": "Cited", "says_not_found": "Says none",
}


def _overview(report: dict) -> Table:
    keys = report["measures"]
    rows, marked = [[Paragraph(one, TINY_HEAD) for one in ("", "Question", *(SHORT[key] for key in keys))]], []

    for at, one in enumerate(report["questions"], start=1):
        cells = []

        for column, key in enumerate(keys, start=2):
            value, weak = one["scores"][key], key in one["weak"]
            cells.append(Paragraph("-" if value is None else f"<b>{value:.2f} *</b>" if weak else f"{value:.2f}", TINY))
            marked += [(column, at)] if weak else []

        rows.append([Paragraph(str(at), TINY), Paragraph(_safe(one["question"]), TINY), *cells])

    return _table(rows, [6 * mm, WIDTH - (6 + 12.4 * len(keys)) * mm, *[12.4 * mm] * len(keys)], marked, side=2.5)


def _by_kind(report: dict) -> Table:
    keys = report["measures"]
    rows = [[Paragraph(one, TINY_HEAD) for one in ("Kind of question", "Asked", *(SHORT[key] for key in keys))]]

    for one in report["kinds"]:
        values = [one["means"][key] for key in keys]
        rows.append([Paragraph(_safe(one["kind"]), TINY), Paragraph(str(one["questions"]), TINY), *[Paragraph("-" if value is None else f"{value:.2f}", TINY) for value in values]])

    return _table(rows, [WIDTH - (10 + 12.4 * len(keys)) * mm, 10 * mm, *[12.4 * mm] * len(keys)], side=2.5)


def _question(at: int, one: dict, numbers: dict, judged_by_ai: bool) -> list:
    kind = [Paragraph(_safe(one["kind"]), QUIET_TEXT)] if one["kind"] else []
    head = [Paragraph(f"{at}. {_safe(one['question'])}", H2), *kind, Paragraph("The right answer", LABEL), Paragraph(_safe(one["reference"]), BODY), Paragraph("InfoMate's answer", LABEL)]
    answer = _markdown(one["answer"])
    parts = [KeepTogether([*head, answer[0]]), *answer[1:]]

    if judged_by_ai:
        keys = [key for key in MEASURES if one["scores"][key] is not None]
        names = [Paragraph(NAMES[key][0], TINY_HEAD) for key in keys]
        values = [Paragraph(f"<b>{_score(one['scores'][key])}{' *' if key in one['weak'] else ''}</b>", SMALL) for key in keys]
        parts += [Spacer(1, 4), KeepTogether([_table([names, values], [WIDTH / max(len(keys), 4)] * len(keys), side=3)])] if keys else [Paragraph("Not scored.", SMALL)]

    said = " ".join(f"{text} <b>{one['review'][key].capitalize()}.</b>" for key, text in ASKED.items()) if one["review"] else "Not judged by hand yet."
    parts += [Paragraph("Judged by hand", LABEL), Paragraph(said, SMALL), Paragraph("Passages the search found, best first. [C1] in the answer is the first one. Their text is at the end", LABEL)]
    parts.append(Paragraph(", ".join(f"P{numbers[passage['document'], passage['text']]} {_safe(passage['document'])}" for passage in one["contexts"]) or "The search found nothing.", SMALL))

    return [*parts, Spacer(1, 8)]


def _agreement(report: dict) -> list:
    found = []

    for key, one in report["agreement"].items():
        if one["compared"]:
            found.append(Paragraph(f"{ASKED[key]} The person and the AI judge agree on {one['agree']} of {one['compared']} answers.", BULLET, bulletText="\u2022"))

    return [Paragraph("The person and the AI judge", H1), *found] if found else []


def _footer(canvas, document):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(QUIET)
    canvas.drawString(18 * mm, 10 * mm, "InfoMate: answer quality report")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {document.page}")
    canvas.restoreState()


def _bullets(texts: list[str]) -> list[Paragraph]:
    return [Paragraph(_safe(text), BULLET, bulletText="\u2022") for text in texts]


def make(report: dict) -> bytes:
    started = datetime.fromisoformat(report["started"])
    about = f"Test of {started.day} {started:%B %Y, %H:%M} UTC"
    numbers: dict[tuple[str, str], int] = {}

    for one in report["questions"]:
        for passage in one["contexts"]:
            numbers.setdefault((passage["document"], passage["text"]), len(numbers) + 1)

    story = [
        Paragraph("Answer quality report", TITLE),
        Paragraph("How well InfoMate answers questions about documents", BODY),
        Paragraph(_safe(about + (f". {report['note']}" if report["note"] else "")), QUIET_TEXT),
        Paragraph("Summary", H1), *_bullets(report["findings"]),
    ]

    if report["judge"]:
        story += [Paragraph("Average scores", H1), _averages(report), *([Paragraph("Scores by kind of question", H1), _by_kind(report)] if report["kinds"] else []), Paragraph("Scores of each question", H1), _overview(report), Spacer(1, 3), Paragraph("* a weak score: below 0.5, or above 0.5 for noise. A dash means not scored.", QUIET_TEXT)]

    story += [
        *_agreement(report), Paragraph("How it was tested", H1), *_bullets(report["method"]), Paragraph("What to keep in mind", H1), *_bullets(report["limits"]),
        PageBreak(), Paragraph("Questions and answers", H1),
    ]

    for at, one in enumerate(report["questions"], start=1):
        story += _question(at, one, numbers, bool(report["judge"]))

    if numbers:
        story += [PageBreak(), Paragraph("Passages", H1), Paragraph("The full text of what the search found.", QUIET_TEXT)]

        for (document, text), number in numbers.items():
            story += [Paragraph(f"P{number}. {_safe(document)}", LABEL), *[Paragraph(_safe(line), SMALL) for line in text.splitlines() if line.strip()]]

    made = io.BytesIO()
    SimpleDocTemplate(
        made, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
        title="InfoMate: answer quality report", author="InfoMate", subject=about, lang="en",
    ).build(story, onFirstPage=_footer, onLaterPages=_footer)

    return made.getvalue()
