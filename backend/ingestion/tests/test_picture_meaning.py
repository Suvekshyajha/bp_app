"""The words in pictures are read, and a vision model describes them."""

from types import SimpleNamespace

import pytest

import captions
import limits
import ocr
import parsers
from media_helpers import docx_with_pictures, pdf_with_pictures, picture

LINE = "This page has a real text layer that is clearly long enough."


def big():
    return picture(600, 300)


def parse(tmp_path, data, kind):
    path = tmp_path / f"a.{kind}"
    path.write_bytes(data)
    return parsers.parse_file(str(path), kind)


@pytest.fixture
def reads(monkeypatch):
    monkeypatch.setattr(limits, "OCR_ENABLED", True)

    def words(text):
        monkeypatch.setattr(ocr, "ocr_page", lambda image: text)

    return words


def test_words_in_a_word_file_picture_are_read(tmp_path, reads):
    reads("Opening hours nine to five")
    parsed = parse(tmp_path, docx_with_pictures(["Before.", big(), "After."]), "docx")
    assert [(b.kind, b.text) for b in parsed.blocks] == [
        ("text", "Before."), ("ocr", "Words in a picture: Opening hours nine to five"), ("text", "After.")]


def test_a_table_in_a_word_file_picture_is_a_table(tmp_path, reads):
    reads("Item | Price\nApple | 1.50")
    parsed = parse(tmp_path, docx_with_pictures([big()]), "docx")
    assert [(b.type, b.kind) for b in parsed.blocks] == [("table", "ocr")]


def test_stray_letters_are_not_kept(tmp_path, reads):
    reads("a 1 |")
    assert parse(tmp_path, docx_with_pictures(["Text.", big()]), "docx").blocks[-1].text == "Text."


def test_a_photo_with_a_printed_caption_is_read_and_described(tmp_path, reads, monkeypatch):
    monkeypatch.setenv("CAPTION_MODEL", "")
    reads("Figure 2: the harbour at dawn")
    parsed = parse(tmp_path, pdf_with_pictures([([], [big()])]), "pdf")
    assert parsed.blocks[0].text == "Figure 2: the harbour at dawn"
    assert len(parsed.images) == 1


def test_a_full_scanned_page_is_not_sent_for_description(tmp_path, reads, monkeypatch):
    monkeypatch.setenv("CAPTION_MODEL", "")
    reads("many words on a scanned page " * 20)
    assert parse(tmp_path, pdf_with_pictures([([], [big()])]), "pdf").images == []


@pytest.mark.parametrize("setting, key, on, name", [
    ("", "k", True, captions.DEFAULT_MODEL),
    ("other-model", "k", True, "other-model"),
    ("off", "k", False, ""),
    ("", "", False, captions.DEFAULT_MODEL),
])
def test_descriptions_are_on_when_there_is_a_key(monkeypatch, setting, key, on, name):
    monkeypatch.setenv("CAPTION_MODEL", setting)
    monkeypatch.setenv("GROQ_API_KEY", key)
    assert (captions.enabled(), captions.model()) == (on, name)


def test_pictures_are_collected_where_the_key_has_been_removed(monkeypatch):
    monkeypatch.setenv("CAPTION_MODEL", "")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert captions.wanted()


@pytest.mark.parametrize("reply, expected", [
    ("<think>hmm</think>A red bus.", "A red bus."),
    ("<think>never finished", None),
    ("  ", None),
])
def test_only_the_description_is_kept(monkeypatch, reply, expected):
    asked = {}

    def create(**kwargs):
        asked.update(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))], usage=None)

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(captions, "_make_client", lambda: client)
    monkeypatch.setenv("CAPTION_MODEL", "")
    assert captions.caption_image(b"jpg") == expected
    assert asked["reasoning_effort"] == "none"
    assert "exactly as written" in asked["messages"][0]["content"][0]["text"]


@pytest.mark.parametrize("own, main, used", [
    ("picture-key", "main-key", "picture-key"),
    ("picture-key", "", "picture-key"),
    ("", "main-key", "main-key"),
    ("", "", ""),
])
def test_pictures_use_their_own_key_when_there_is_one(monkeypatch, own, main, used):
    monkeypatch.setenv("CAPTION_MODEL", "")
    monkeypatch.setenv("CAPTION_GROQ_API_KEY", own)
    monkeypatch.setenv("GROQ_API_KEY", main)

    assert captions.api_key() == used
    assert captions.enabled() is bool(used)

    if used:
        assert captions._make_client().api_key == used


def test_the_picture_key_is_removed_from_the_parser_process():
    assert parsers._SECRET_NAME.search("CAPTION_GROQ_API_KEY")
