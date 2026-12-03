"""Finding tables from where words sit on a page, for tables with no drawn
lines (PDF text) and for scanned pages (OCR boxes). Rules, not a model: a
table with empty or badly aligned cells can still be missed.

A word is (x0, x1, top, bottom, text).
"""

import re
from statistics import median

MIN_ROWS = 3
COLUMN_GAP = 1.2   # in line heights: a wider gap starts a new cell
ALIGN = 1.5        # in line heights: how far a column may wander
ROW_GAP = 2.5      # in line heights: a wider space ends the table
MAX_CELL = 60
# Cells of prose columns are long; table cells are mostly short
MAX_AVERAGE_TWO = 22
MAX_AVERAGE = 24
_MARKER = re.compile(r"^(?:[•·▪◦*\-–—]|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)])$")


def clean_cell(text) -> str:
    """One line, and no "|" of its own: that separates the cells."""

    return " ".join(str(text or "").split()).replace("|", "¦")


def looks_like_table(rows: list[list[str]]) -> bool:
    """False for prose set in columns and for bulleted or numbered lists."""

    cells = [cell for row in rows for cell in row]

    if not cells or max(map(len, cells)) > MAX_CELL:
        return False

    columns = max(map(len, rows))
    limit = MAX_AVERAGE_TWO if columns <= 2 else MAX_AVERAGE

    if sum(map(len, cells)) / len(cells) > limit:
        return False

    return not all(row and _MARKER.match(row[0]) for row in rows)


def lines(words) -> list[list[list]]:
    """Words grouped into lines, each a list of cells [x0, x1, top, bottom, text]."""

    if not words:
        return []

    height = median(w[3] - w[2] for w in words) or 1
    grouped: list[list] = []

    for word in sorted(words, key=lambda w: (w[2] + w[3]) / 2):
        middle = (word[2] + word[3]) / 2

        if grouped and middle - (grouped[-1][0][2] + grouped[-1][0][3]) / 2 <= height / 2:
            grouped[-1].append(word)
        else:
            grouped.append([word])

    result = []

    for line in grouped:
        cells: list[list] = []

        for x0, x1, top, bottom, text in sorted(line):
            if cells and x0 - cells[-1][1] <= COLUMN_GAP * height:
                cell = cells[-1]
                cell[1:] = [max(cell[1], x1), min(cell[2], top), max(cell[3], bottom), f"{cell[4]} {text}"]
            else:
                cells.append([x0, x1, top, bottom, text])

        result.append(cells)

    return result


def _follows(above: list, below: list, height: float) -> bool:
    if len(above) < 2 or len(above) != len(below):
        return False

    if min(c[2] for c in below) - max(c[3] for c in above) > ROW_GAP * height:
        return False

    # Left, right or centre aligned
    return all(
        min(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[0] + a[1] - b[0] - b[1]) / 2) <= ALIGN * height
        for a, b in zip(above, below)
    )


def runs(found: list[list[list]]) -> list[tuple[int, int]]:
    """The (start, end) line numbers of each table among `found`."""

    heights = [c[3] - c[2] for line in found for c in line]

    if not heights:
        return []

    height = median(heights) or 1
    tables = []
    start = 0

    for end in range(1, len(found) + 1):
        if end < len(found) and _follows(found[end - 1], found[end], height):
            continue

        rows = [[clean_cell(c[4]) for c in line] for line in found[start:end]]

        if end - start >= MIN_ROWS and len(rows[0]) >= 2 and looks_like_table(rows):
            tables.append((start, end))

        start = end

    return tables


def row_text(line: list) -> str:
    return " | ".join(clean_cell(c[4]) for c in line)


def find(words) -> list[tuple[float, float, float, float, str]]:
    """Tables as (top, bottom, left, right, text), like parsers._pdf_tables."""

    found = lines(words)
    tables = []

    for start, end in runs(found):
        cells = [c for line in found[start:end] for c in line]
        tables.append((
            min(c[2] for c in cells), max(c[3] for c in cells),
            min(c[0] for c in cells), max(c[1] for c in cells),
            "\n".join(row_text(line) for line in found[start:end]),
        ))

    return tables


def page_text(words) -> str:
    """The whole page as text, the rows of its tables written with " | "."""

    found = lines(words)
    in_table = {n for start, end in runs(found) for n in range(start, end)}

    return "\n".join(
        row_text(line) if n in in_table else " ".join(c[4] for c in line)
        for n, line in enumerate(found)
    )
