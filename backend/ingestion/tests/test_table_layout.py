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
