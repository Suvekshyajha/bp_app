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
# A column of short labels beside longer text is a table; prose columns do not
# have short lines on the left
MAX_LABEL = 30
MAX_LABEL_AVERAGE = 16
MAX_LONG_CELL = 120
MIN_FILLED = 0.6   # share of cells with words in them
# Cells of prose columns are long; table cells are mostly short
MAX_AVERAGE_TWO = 22
MAX_AVERAGE = 24
_MARKER = re.compile(r"^(?:[•·▪◦*\-–—]|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)])$")


def clean_cell(text) -> str:
    """One line, and no "|" of its own: that separates the cells."""

    return " ".join(str(text or "").split()).replace("|", "¦")


def looks_like_table(rows: list[list[str]]) -> bool:
    """False for prose set in columns and for bulleted or numbered lists."""

    cells = [cell for row in rows for cell in row if cell]

    if not cells:
        return False

    if all(row and _MARKER.match(row[0]) for row in rows):
        return False

    columns = max(map(len, rows))
    labels = [row[0] for row in rows if row and row[0]]
    labelled = (
        columns >= 2 and labels
        and max(map(len, labels)) <= MAX_LABEL
        and sum(map(len, labels)) / len(labels) <= MAX_LABEL_AVERAGE
        # Labels start like names, not like the middle of a sentence
        and all(not label[0].islower() for label in labels)
    )

    if max(map(len, cells)) > (MAX_LONG_CELL if labelled else MAX_CELL):
        return False

    limit = MAX_AVERAGE_TWO if columns <= 2 else MAX_AVERAGE

    if not labelled and sum(map(len, cells)) / len(cells) > limit:
        return False

    # Two columns of words that mostly start in the middle of a sentence are
    # prose in narrow columns
    if columns == 2 and not any(ch.isdigit() for cell in cells for ch in cell):
        if sum(cell[0].islower() for cell in cells) * 2 > len(cells):
            return False

    return True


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


def _aligned(a, b, height: float) -> bool:
    """Left, right or centre aligned."""

    return min(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[0] + a[1] - b[0] - b[1]) / 2) <= ALIGN * height


def _match(cells: list, columns: list, height: float) -> list[int] | None:
    """The column of each cell, left to right, or None if one fits nowhere."""

    places = []
    next_free = 0

    for cell in cells:
        for index in range(next_free, len(columns)):
            if _aligned(cell, columns[index], height):
                places.append(index)
                next_free = index + 1
                break
        else:
            return None

    return places


def _near(above: list, below: list, height: float) -> bool:
    return min(c[2] for c in below) - max(c[3] for c in above) <= ROW_GAP * height


def _table_at(found: list, start: int, height: float) -> tuple[int, list[list[str]]]:
    """Reads rows from line `start` on: (the line after the last one, rows)."""

    columns = list(found[start])
    placed = [list(zip(range(len(columns)), found[start]))]
    end = start + 1

    while end < len(found) and _near(found[end - 1], found[end], height):
        line = found[end]
        places = _match(line, columns, height)

        if places is not None and len(line) >= 2:
            placed.append(list(zip(places, line)))

        elif len(line) > len(columns):
            # A fuller row: the earlier ones had empty cells (such as top left)
            moved = [_match([c for _, c in row], line, height) for row in placed]

            if any(m is None for m in moved):
                break

            placed = [list(zip(m, [c for _, c in row])) for m, row in zip(moved, placed)]
            columns = list(line)
            placed.append(list(enumerate(line)))

        elif places is not None and len(line) == 1 and end + 1 < len(found):
            # One cell alone counts only inside a table: a full row must follow
            after = found[end + 1]

            if len(after) < 2 or _match(after, columns, height) is None or not _near(line, after, height):
                break

            placed.append(list(zip(places, line)))

        else:
            break

        end += 1

    rows: list[list[str]] = []

    for row in placed:
        texts = [""] * len(columns)

        for index, cell in row:
            texts[index] = clean_cell(cell[4])

        # Text alone in a later column, under a long cell: that cell wrapped
        if len(row) == 1 and row[0][0] > 0 and rows and len(rows[-1][row[0][0]]) > MAX_AVERAGE_TWO:
            rows[-1][row[0][0]] += " " + texts[row[0][0]]
        else:
            rows.append(texts)

    return end, rows


def _accept(rows: list[list[str]]) -> bool:
    columns = len(rows[0]) if rows else 0

    if columns < 2:
        return False

    full = sum(all(row) for row in rows)
    filled = sum(bool(cell) for row in rows for cell in row) / (columns * len(rows))

    if len(rows) < MIN_ROWS:
        # A header and one row: only with three columns or more, and figures
        if len(rows) < 2 or columns < 3 or full < 2 or not any(ch.isdigit() for ch in "".join(rows[1])):
            return False

    return full >= 1 and filled >= MIN_FILLED and looks_like_table(rows)


def runs(found: list[list[list]]) -> list[tuple[int, int, list[list[str]]]]:
    """(first line, line after the last, rows) of each table among `found`."""

    heights = [c[3] - c[2] for line in found for c in line]

    if not heights:
        return []

    height = median(heights) or 1
    tables = []
    start = 0

    while start < len(found):
        if len(found[start]) >= 2:
            end, rows = _table_at(found, start, height)

            if _accept(rows):
                tables.append((start, end, rows))
                start = end
                continue

        start += 1

    return tables


def _join(rows: list[list[str]]) -> str:
    return "\n".join(" | ".join(row) for row in rows)


def find(words) -> list[tuple[float, float, float, float, str]]:
    """Tables as (top, bottom, left, right, text), like parsers._pdf_tables."""

    found = lines(words)
    tables = []

    for start, end, rows in runs(found):
        cells = [c for line in found[start:end] for c in line]
        tables.append((
            min(c[2] for c in cells), max(c[3] for c in cells),
            min(c[0] for c in cells), max(c[1] for c in cells),
            _join(rows),
        ))

    return tables


def page_text(words) -> str:
    """The whole page as text, the rows of its tables written with " | "."""

    found = lines(words)
    starts = {start: (end, rows) for start, end, rows in runs(found)}
    out: list[str] = []
    n = 0

    while n < len(found):
        if n in starts:
            n, rows = starts[n]
            out.append(_join(rows))
        else:
            out.append(" ".join(c[4] for c in found[n]))
            n += 1

    return "\n".join(out)
