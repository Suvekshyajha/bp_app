"""The process that opens uploaded files has no use for keys, so it holds none."""

import os

import parsers
from doc_model import ParsedDocument


def test_secrets_are_removed_from_the_parser_process(monkeypatch):
    for name in ("GROQ_API_KEY", "CHAT_ENCRYPTION_KEYS", "INGEST_SERVICE_TOKEN",
                 "DATABASE_URL", "STORAGE_SECRET_ACCESS_KEY", "DB_PASSWORD"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("MAX_OCR_PAGES", "7")
    monkeypatch.setattr(os, "environ", os.environ.copy())

    monkeypatch.setattr(parsers.multiprocessing, "parent_process", lambda: object())
    parsers._drop_secrets()

    assert not [n for n in os.environ if n.endswith(("API_KEY", "TOKEN", "ACCESS_KEY", "PASSWORD", "_KEYS", "DATABASE_URL"))]
    assert os.environ["MAX_OCR_PAGES"] == "7"


def test_the_service_itself_keeps_its_settings(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    parsers._drop_secrets()
    assert os.environ["GROQ_API_KEY"] == "x"


def test_the_child_drops_them_before_reading_the_file(monkeypatch):
    order = []
    monkeypatch.setattr(parsers, "_drop_secrets", lambda: order.append("drop"))
    monkeypatch.setattr(parsers, "_limit_memory", lambda kind: None)
    monkeypatch.setattr(parsers, "parse_file", lambda path, kind: order.append("read") or ParsedDocument([], "txt", None))
    sent = type("Pipe", (), {"send": lambda self, x: None, "close": lambda self: None})()

    parsers._child_main(sent, "file", "txt")

    assert order == ["drop", "read"]
