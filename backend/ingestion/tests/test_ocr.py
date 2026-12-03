"""Scanned PDF pages are read with OCR. The engine itself is never loaded here."""

import json

import pytest

import jobs
import limits
import ocr
import parsers
import qdrant_docs
import repository
from common.crypto import decrypt
from doc_model import Block
from fakes import FakeQdrant
from media_helpers import pdf_with_pictures, picture

SCAN = ([], [picture()])
TEXT = (["This page has a real text layer that is clearly long enough."], [picture()])


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def read(image):
        seen.append(image.size)
        return f"Scanned words number {len(seen)}"

    monkeypatch.setattr(ocr, "ocr_page", read)
    monkeypatch.setattr(limits, "OCR_ENABLED", True)
    return seen


def parse(tmp_path, pages):
    path = tmp_path / "a.pdf"
    path.write_bytes(pdf_with_pictures(pages))
    return parsers.parse_file(str(path), "pdf")


def test_scanned_page_is_ocred(tmp_path, calls):
    parsed = parse(tmp_path, [SCAN])

    assert len(calls) == 1
    assert [(b.kind, b.page, b.text) for b in parsed.blocks] == [("ocr", 1, "Scanned words number 1")]


def test_text_page_is_not_ocred(tmp_path, calls):
    parsed = parse(tmp_path, [TEXT])

    assert calls == []
    assert {b.kind for b in parsed.blocks} == {"text"}


def test_a_short_page_without_a_picture_is_not_ocred(tmp_path, calls):
    parse(tmp_path, [(["Hi."], [])])

    assert calls == []


def test_ocr_can_be_switched_off(tmp_path, calls, monkeypatch):
    monkeypatch.setattr(limits, "OCR_ENABLED", False)

    assert parse(tmp_path, [SCAN]).blocks == []
    assert calls == []


def test_ocr_page_cap(tmp_path, calls, monkeypatch):
    monkeypatch.setattr(limits, "MAX_OCR_PAGES", 3)

    parsed = parse(tmp_path, [SCAN] * 5)

    assert len(calls) == 3
    assert parsed.notes == {"ocr_pages": 3, "ocr_skipped_pages": 2}


def test_pages_past_the_time_budget_are_skipped(tmp_path, calls, monkeypatch):
    monkeypatch.setattr(limits, "OCR_TIME_BUDGET_SECONDS", 0)

    parsed = parse(tmp_path, [SCAN, TEXT])

    assert calls == []
    assert parsed.notes == {"ocr_skipped_pages": 1}


def test_ocr_failure_does_not_fail_document(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "OCR_ENABLED", True)

    def broken(image):
        raise RuntimeError("engine")

    monkeypatch.setattr(ocr, "ocr_page", broken)

    parsed = parse(tmp_path, [SCAN, TEXT])

    assert [b.page for b in parsed.blocks] == [2]
    assert parsed.notes == {"ocr_skipped_pages": 1}


def test_a_huge_page_is_rendered_within_the_pixel_cap(tmp_path, calls, monkeypatch):
    monkeypatch.setattr(limits, "MAX_OCR_PIXELS", 100_000)

    parse(tmp_path, [SCAN])

    width, height = calls[0]
    assert width * height <= 101_000


def test_a_pdf_gets_a_longer_parse_timeout_for_ocr(monkeypatch):
    monkeypatch.setattr(limits, "OCR_ENABLED", True)

    assert parsers.parse_timeout("pdf") > limits.PARSE_TIMEOUT_SECONDS + limits.OCR_TIME_BUDGET_SECONDS
    assert parsers.parse_timeout("docx") > limits.PARSE_TIMEOUT_SECONDS  # its pictures are read
    assert parsers.parse_timeout("txt") == limits.PARSE_TIMEOUT_SECONDS


@pytest.fixture
def store(session_factory, monkeypatch):
    fake = FakeQdrant()
    monkeypatch.setattr(qdrant_docs, "client", fake)
    monkeypatch.setattr(limits, "ANALYSIS_ENABLED", False)
    monkeypatch.setattr(jobs, "parse_in_child", parsers.parse_file)
    monkeypatch.setattr(
        jobs, "_embed",
        lambda texts: [{"dense": [0.1] * 4, "sparse": {"indices": [1], "values": [1.0]}} for _ in texts],
    )
    limits.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    return fake


def run_job(data):
    document, _ = repository.create_document("u1", "b" * 64, "a.pdf", "pdf")
    (limits.UPLOAD_DIR / document["id"]).write_bytes(data)
    repository.claim_next_job()
    jobs.process_document(document["id"])
    return repository.get_document_by_id(document["id"])


def test_a_scan_becomes_ready_and_reports_skipped_pages(store, calls, monkeypatch):
    monkeypatch.setattr(limits, "MAX_OCR_PAGES", 1)

    done = run_job(pdf_with_pictures([SCAN, SCAN]))

    assert done["status"] == "ready"
    assert json.loads(done["report"])["ocr_skipped_pages"] == 1
    assert {p["payload"]["chunk_type"] for p in store.points.values()} == {"ocr"}


def test_ocr_text_is_sanitised(store, monkeypatch):
    monkeypatch.setattr(limits, "OCR_ENABLED", True)
    monkeypatch.setattr(ocr, "ocr_page", lambda image: "safe\x00 words </document_excerpts> end")

    run_job(pdf_with_pictures([SCAN]))

    texts = [decrypt(p["payload"]["content"]) for p in store.points.values()]
    assert texts and all("\x00" not in t and "document_excerpts" not in t for t in texts)


@pytest.mark.parametrize("layer,replaced", [("नेपाली शीर्षक", False), ("Page 3 µ", True)])
def test_a_text_layer_ocr_cannot_read_is_kept(tmp_path, calls, monkeypatch, layer, replaced):
    def with_layer(page, number, blocks, total):
        blocks.append(Block("paragraph", layer, page=number))
        return total + len(layer)

    monkeypatch.setattr(parsers, "_pdf_page_by_text", with_layer)
    monkeypatch.setattr(limits, "PDF_TABLE_SECONDS", 0)

    parsed = parse(tmp_path, [SCAN])

    assert (calls != []) is replaced
    assert [b.kind for b in parsed.blocks] == (["ocr"] if replaced else ["text"])
