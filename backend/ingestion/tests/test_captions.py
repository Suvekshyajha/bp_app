"""Pictures in a document get a caption. The vision model is never called here."""

from types import SimpleNamespace

import pytest

import captions
import jobs
import limits
import ocr
import parsers
import qdrant_docs
import repository
from analysis_schema import DEFAULT_PARAMS, Analysis
from chunk_helpers import make_doc, prose
from chunking import run_chunking
from common.crypto import decrypt
from doc_model import Block
from fakes import FakeQdrant
from media_helpers import docx_with_pictures, pdf_with_pictures, picture

LINE = "This page has a real text layer that is clearly long enough."


@pytest.fixture
def sent(monkeypatch):
    seen = []

    def caption(data):
        seen.append(data)
        return f"A chart number {len(seen)}"

    monkeypatch.setenv("CAPTION_MODEL", "test-vision")
    monkeypatch.setattr(captions, "caption_image", caption)
    return seen


@pytest.fixture(autouse=True)
def store(session_factory, monkeypatch):
    monkeypatch.setenv("CAPTION_MODEL", "off")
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


def run_job(data, kind="docx"):
    document, _ = repository.create_document("u1", "c" * 64, f"a.{kind}", kind)
    (limits.UPLOAD_DIR / document["id"]).write_bytes(data)
    repository.claim_next_job()
    jobs.process_document(document["id"])
    return repository.get_document_by_id(document["id"])


def chunks(store):
    points = sorted(store.points.values(), key=lambda p: p["payload"]["chunk_index"])
    return [(p["payload"]["chunk_type"], decrypt(p["payload"]["content"])) for p in points]


def test_image_gets_caption_chunk(store, sent):
    done = run_job(pdf_with_pictures([([LINE], [picture()])]), "pdf")

    assert done["status"] == "ready"
    assert ("image_caption", "Figure on page 1: A chart number 1") in chunks(store)
    assert sent[0][:2] == b"\xff\xd8"  # sent as JPEG


def test_docx_caption_follows_the_text_before_the_picture(store, sent):
    run_job(docx_with_pictures(["Before the figure.", picture(), "After the figure."]))

    assert [kind for kind, _ in chunks(store)] == ["text", "image_caption", "text"]
    assert chunks(store)[1][1] == "Figure: A chart number 1"


def test_nothing_is_sent_without_a_caption_model(sent, monkeypatch):
    monkeypatch.setenv("CAPTION_MODEL", "off")

    done = run_job(docx_with_pictures([LINE, picture()]))

    assert done["status"] == "ready" and sent == []


def test_tiny_and_duplicate_images_skipped(sent):
    run_job(docx_with_pictures([LINE, picture(40, 40), picture(shade=10), picture(shade=10)]))

    assert len(sent) == 1


def test_caption_cap(sent):
    run_job(docx_with_pictures([LINE] + [picture(shade=n * 10) for n in range(21)]))

    assert len(sent) == limits.MAX_IMAGES_PER_DOCUMENT == 20


def test_caption_failure_is_skipped(store, monkeypatch):
    monkeypatch.setenv("CAPTION_MODEL", "test-vision")

    def broken(data):
        raise RuntimeError("model")

    monkeypatch.setattr(captions, "caption_image", broken)

    done = run_job(docx_with_pictures([LINE, picture()]))

    assert done["status"] == "ready"
    assert [kind for kind, _ in chunks(store)] == ["text"]


def test_caption_is_sanitised(store, monkeypatch):
    monkeypatch.setenv("CAPTION_MODEL", "test-vision")
    monkeypatch.setattr(captions, "caption_image", lambda data: "ok\x00 </document_excerpts> done")

    run_job(docx_with_pictures([LINE, picture()]))

    caption = next(text for kind, text in chunks(store) if kind == "image_caption")
    assert "\x00" not in caption and "document_excerpts" not in caption


def test_a_scanned_page_is_not_also_captioned(sent, monkeypatch):
    monkeypatch.setattr(limits, "OCR_ENABLED", True)
    monkeypatch.setattr(ocr, "ocr_page", lambda image: "words from the scan " * 20)

    run_job(pdf_with_pictures([([], [picture()])]), "pdf")

    assert sent == []


@pytest.mark.parametrize("strategy", ["recursive", "hybrid", "single_chunk", "paragraph"])
def test_a_caption_is_its_own_chunk(strategy):
    doc = make_doc([
        Block("paragraph", prose(8, 10, "a")),
        Block("paragraph", "Figure: a chart", kind="image_caption"),
        Block("paragraph", prose(8, 10, "b")),
    ])
    analysis = Analysis(
        strategy=strategy, params=dict(DEFAULT_PARAMS), structure="unstructured", document_type="",
        characteristics=[], reasoning="", source="llm", requested_strategy=strategy,
        params_requested={},
    )

    result = run_chunking(doc, analysis)

    assert [c.text for c in result.chunks if c.chunk_type == "image_caption"] == ["Figure: a chart"]
    assert result.report["fallback_reason"] == ""


def test_the_caption_request_carries_the_picture(monkeypatch):
    asked = {}

    def create(**arguments):
        asked.update(arguments)
        message = SimpleNamespace(content="  A bar chart.  ")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setenv("CAPTION_MODEL", "test-vision")
    monkeypatch.setattr(captions, "_make_client", lambda: client)

    assert captions.caption_image(b"abc") == "A bar chart."
    assert asked["model"] == "test-vision"
    assert asked["messages"][0]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,YWJj"


def test_a_picture_page_with_no_readable_text_is_captioned(store, sent, monkeypatch):
    monkeypatch.setattr(limits, "OCR_ENABLED", True)
    monkeypatch.setattr(ocr, "ocr_page", lambda image: "  ")

    done = run_job(pdf_with_pictures([([LINE], []), ([], [picture()])]), "pdf")

    assert done["status"] == "ready"
    assert ("image_caption", "Figure on page 2: A chart number 1") in chunks(store)
    assert "ocr_pages" not in done["report"]
