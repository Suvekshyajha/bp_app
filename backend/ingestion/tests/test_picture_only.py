"""A file that holds only pictures is accepted, and says it could not read them."""

import pytest

import jobs
import limits
import ocr
import parsers
from doc_model import ParsedDocument
from media_helpers import pdf_with_pictures, picture


def parse(tmp_path, pages):
    path = tmp_path / "a.pdf"
    path.write_bytes(pdf_with_pictures(pages))
    return parsers.parse_file(str(path), "pdf")


def finished(parsed):
    jobs._describe_unread_pictures(parsed)
    return [(block.kind, block.text) for block in parsed.blocks]


@pytest.fixture(autouse=True)
def no_captions(monkeypatch):
    monkeypatch.delenv("CAPTION_MODEL", raising=False)
    monkeypatch.setattr(limits, "OCR_ENABLED", True)
    monkeypatch.setattr(ocr, "ocr_page", lambda image: "")


def test_a_pdf_of_pictures_without_words_gets_a_note(tmp_path):
    blocks = finished(parse(tmp_path, [([], [picture()]), ([], [picture(shade=10)])]))

    assert len(blocks) == 1
    assert "pages 1, 2" in blocks[0][1] and "could not be read" in blocks[0][1]


def test_a_file_with_text_gets_no_note(tmp_path):
    text = "This page has a real text layer that is clearly long enough."

    assert len(finished(parse(tmp_path, [([text], [picture()])]))) == 1


def test_a_page_that_could_not_be_tried_is_not_covered_up(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "MAX_OCR_PAGES", 0)

    assert finished(parse(tmp_path, [([], [picture()])])) == []


def test_an_empty_document_without_pictures_still_has_nothing():
    assert finished(ParsedDocument(blocks=[], source_type="pdf", page_count=1)) == []


def test_pictures_are_still_captioned_when_ocr_fails(tmp_path, monkeypatch):
    def broken(image):
        raise RuntimeError("engine missing")

    monkeypatch.setattr(ocr, "ocr_page", broken)
    monkeypatch.setenv("CAPTION_MODEL", "x")

    assert len(parse(tmp_path, [([], [picture()])]).images) == 1


def test_a_word_file_with_only_a_picture_gets_a_note(tmp_path):
    import io

    import docx

    from media_helpers import png_bytes

    document = docx.Document()
    document.add_picture(io.BytesIO(png_bytes(picture())))
    path = tmp_path / "a.docx"
    document.save(path)

    blocks = finished(parsers.parse_file(str(path), "docx"))

    assert len(blocks) == 1 and "could not be read" in blocks[0][1]
