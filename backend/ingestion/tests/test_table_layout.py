"""Tables without drawn lines, columns that are not tables, cells holding "|",
and tables on scanned pages."""

from types import SimpleNamespace

import numpy

import ocr
import parsers
import table_layout
from media_helpers import docx_with_pictures


def positioned_pdf(rows, xs):
    """One page: rows[i][j] written at column xs[j], no ruling lines."""

    content = "".join(
        f"BT /F1 11 Tf {x} {720 - 18 * i} Td ({text}) Tj ET\n"
        for i, row in enumerate(rows) for x, text in zip(xs, row)
    ).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R "
        b"/Resources << /Font << /F1 3 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref
    return bytes(out)


def parse(tmp_path, data, kind="pdf"):
    path = tmp_path / f"f.{kind}"
    path.write_bytes(data)
    return parsers.parse_file(str(path), kind)


def tables(parsed):
    return [block.text for block in parsed.blocks if block.type == "table"]


TWO = [["Item", "Price"], ["Apple", "1.50"], ["Pear", "2.00"], ["Plum", "0.75"]]


def test_a_two_column_table_without_lines_is_found(tmp_path):
    parsed = parse(tmp_path, positioned_pdf(TWO, [72, 250]))
    assert tables(parsed) == ["Item | Price\nApple | 1.50\nPear | 2.00\nPlum | 0.75"]


def test_two_columns_of_prose_are_not_a_table(tmp_path):
    prose = [["the committee met in the spring and", "later that year the same members"],
             ["agreed that the work should carry on", "returned to look at what had been"],
             ["for as long as the funding allowed it", "done and what still remained to do"],
             ["and then everyone went home again", "before the winter arrived in force"]]
    assert tables(parse(tmp_path, positioned_pdf(prose, [72, 320]))) == []


def test_a_numbered_list_is_not_a_table(tmp_path):
    rows = [["1.", "Open it"], ["2.", "Fill it"], ["3.", "Close it"]]
    assert tables(parse(tmp_path, positioned_pdf(rows, [72, 120]))) == []


def test_spaced_prose_columns_are_not_a_table():
    line = "the committee met in the spring and      later that year the same members      came back to it"
    assert all(b.type != "table" for b in parsers._pdf_segment_blocks([line] * 4, 1))


def test_a_pipe_inside_a_cell_does_not_make_a_column(tmp_path):
    from docx import Document

    document = Document()
    table = document.add_table(rows=2, cols=2)
    for cell, text in zip([*table.rows[0].cells, *table.rows[1].cells], ["Name", "Code", "a|b", "7"]):
        cell.text = text
    path = tmp_path / "t.docx"
    document.save(path)
    assert tables(parsers.parse_file(str(path), "docx")) == ["Name | Code\na¦b | 7"]
    markdown = b"| Name | Code |\n|---|---|\n| a\\|b | 7 |\n"
    assert tables(parse(tmp_path, markdown, "md")) == ["Name | Code\na¦b | 7"]
    assert tables(parse(tmp_path, positioned_pdf([["Name", "Code"], ["a|b", "7"], ["c", "8"]], [72, 250]))) \
        == ["Name | Code\na¦b | 7\nc | 8"]


def box(x, y, text):
    width = 9 * len(text)
    return [[x, y], [x + width, y], [x + width, y + 20], [x, y + 20]], text


def test_a_scanned_table_keeps_rows_and_columns(monkeypatch):
    found = [box(50, 10, "Price list"), box(400, 102, "Price"), box(50, 100, "Item"),
             box(50, 140, "Apple"), box(400, 141, "1.50"), box(50, 180, "Pear"), box(400, 180, "2.00")]
    result = SimpleNamespace(boxes=numpy.array([b for b, _ in found]), txts=tuple(t for _, t in found))
    monkeypatch.setattr(ocr, "load", lambda: lambda image: result)
    from PIL import Image

    assert ocr.ocr_page(Image.new("RGB", (10, 10))) == "Price list\nItem | Price\nApple | 1.50\nPear | 2.00"


def test_scanned_text_without_a_table_is_unchanged(monkeypatch):
    found = [box(50, 10, "first line of words"), box(50, 50, "second line of words")]
    result = SimpleNamespace(boxes=numpy.array([b for b, _ in found]), txts=tuple(t for _, t in found))
    monkeypatch.setattr(ocr, "load", lambda: lambda image: result)
    from PIL import Image

    assert ocr.ocr_page(Image.new("RGB", (10, 10))) == "first line of words\nsecond line of words"


# ---------- empty cells, two rows, long text, short phrases ----------

def grid(rows, xs, line=18):
    """Words for table_layout: None = an empty cell."""

    return [
        (x, x + 5 * len(text), line * i, line * i + 11, text)
        for i, row in enumerate(rows) for x, text in zip(xs, row) if text
    ]


def found_text(words):
    return [t[4] for t in table_layout.find(words)]


def test_empty_cells_keep_their_column():
    rows = [["Item", "Qty", "Price"], ["Apple", None, "1.50"], ["Pear", "5", None], ["Plum", "9", "0.75"]]
    assert found_text(grid(rows, [72, 250, 400])) == [
        "Item | Qty | Price\nApple |  | 1.50\nPear | 5 | \nPlum | 9 | 0.75"]


def test_an_empty_top_left_cell_and_a_lone_row():
    rows = [[None, "2024", "2025"], ["Sales", "10", "12"], ["Costs", "7", "8"]]
    assert found_text(grid(rows, [72, 250, 400])) == [" | 2024 | 2025\nSales | 10 | 12\nCosts | 7 | 8"]
    rows = [["Item", "Price"], ["Apple", "1.50"], ["Total", None], ["Plum", "0.75"]]
    assert found_text(grid(rows, [72, 250])) == ["Item | Price\nApple | 1.50\nTotal | \nPlum | 0.75"]


def test_a_two_row_table_needs_three_columns_and_numbers():
    assert found_text(grid([["Item", "Qty", "Price"], ["Apple", "3", "1.50"]], [72, 250, 400]))
    assert not found_text(grid([["one", "two", "three"], ["four", "five", "six"]], [72, 250, 400]))


def test_long_descriptions_beside_short_labels_are_a_table():
    long = "keeps the whole service running through the night without help"
    rows = [["Name", "What it does"], ["Worker", long], ["Parser", long], [None, "and also on Sundays"], ["Store", long]]
    text = found_text(grid(rows, [72, 200]))
    assert len(text) == 1 and f"Parser | {long} and also on Sundays" in text[0]


def test_short_newspaper_columns_are_not_a_table():
    rows = [["the spring came", "and the river"], ["rose over its", "banks until the"],
            ["whole valley lay", "under water for"], ["many long weeks", "of that year"]]
    assert found_text(grid(rows, [72, 250])) == []


def test_a_tilted_scan_is_straightened():
    import math

    angle = math.radians(4)

    def turned(x, y, text):
        points, _ = box(x, y, text)
        return [[px * math.cos(angle) - py * math.sin(angle), px * math.sin(angle) + py * math.cos(angle)]
                for px, py in points], text

    found = [turned(x, y, t) for y, row in zip((100, 140, 180), (("Item", "Price"), ("Apple", "1.50"), ("Pear", "2.00")))
             for x, t in zip((50, 600), row)]
    assert ocr.layout([b for b, _ in found], [t for _, t in found]) == "Item | Price\nApple | 1.50\nPear | 2.00"


def test_an_unclear_scan_is_read_again_after_sharpening(monkeypatch):
    from PIL import Image

    seen = []

    def engine(array):
        seen.append(array.shape)
        poor = len(seen) == 1
        points, _ = box(5, 5, "word")
        return SimpleNamespace(boxes=numpy.array([points]), txts=("w0rd" if poor else "word",),
                               scores=(0.4 if poor else 0.95,))

    monkeypatch.setattr(ocr, "load", lambda: engine)
    assert ocr.ocr_page(Image.new("RGB", (100, 100))) == "word"
    assert len(seen) == 2 and seen[1][0] > seen[0][0]


# ---------- a picture of a table on a page that has text ----------

def with_picture(tmp_path, monkeypatch, read):
    from PIL import Image
    from media_helpers import pdf_with_pictures
    import limits

    monkeypatch.setattr(limits, "OCR_ENABLED", True)
    monkeypatch.setattr(ocr, "ocr_page", lambda image: read)
    text = ["This page has a real text layer that is clearly long enough."]
    return parse(tmp_path, pdf_with_pictures([(text, [Image.new("RGB", (600, 300), "white")])]))


def test_a_picture_of_a_table_on_a_text_page_is_read(tmp_path, monkeypatch):
    parsed = with_picture(tmp_path, monkeypatch, "Caption\nItem | Price\nApple | 1.50\nPear | 2.00")
    assert [(b.kind, b.text) for b in parsed.blocks if b.type == "table"] == [
        ("ocr", "Item | Price\nApple | 1.50\nPear | 2.00")]
    assert any("real text layer" in b.text for b in parsed.blocks)


def test_a_few_words_in_a_picture_are_kept_as_such(tmp_path, monkeypatch):
    parsed = with_picture(tmp_path, monkeypatch, "a sign on a wall")
    assert [b.text for b in parsed.blocks if b.kind == "ocr"] == ["Words in a picture: a sign on a wall"]
    assert parsed.notes == {}
