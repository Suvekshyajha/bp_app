"""Every chunk says what it holds (text, table, ocr, image_caption), and a
table is its own chunk whatever strategy the analysis chose."""

import pytest

import limits
from analysis_schema import DEFAULT_PARAMS, Analysis
from chunk_helpers import make_doc, prose, words
from chunking import run_chunking
from doc_model import Block, Chunk


def analysis(strategy, **overrides):
    values = dict(DEFAULT_PARAMS)
    values.update(overrides)
    return Analysis(
        strategy=strategy, params=values, structure="unstructured", document_type="",
        characteristics=[], reasoning="", source="llm", requested_strategy=strategy,
        params_requested={"chunk_size": values["chunk_size"], "chunk_overlap": values["chunk_overlap"]},
    )


def table(rows, columns=3):
    header = " | ".join(f"Col{c}" for c in range(columns))
    body = [" | ".join(f"r{r}c{c}" for c in range(columns)) for r in range(rows)]
    return Block("table", "\n".join([header] + body))


def mixed_doc(rows=3):
    return make_doc([
        Block("heading", "Intro", level=1),
        Block("paragraph", prose(12, 12, "before")),
        table(rows),
        Block("paragraph", prose(12, 12, "after")),
    ])


def test_a_chunk_has_a_type_text_by_default():
    assert Chunk(0, "x", 1, None, None, [(0, 0, 1)]).chunk_type == "text"
    assert Block("paragraph", "x").kind == "text"


@pytest.mark.parametrize("strategy", [
    "recursive", "heading_aware", "paragraph", "sentence", "fixed_size", "sliding_window", "hybrid",
])
def test_table_is_its_own_chunk_whatever_the_strategy(strategy):
    result = run_chunking(mixed_doc(), analysis(strategy, chunk_overlap=0))

    tables = [c for c in result.chunks if c.chunk_type == "table"]

    assert len(tables) == 1
    assert "Col0 | Col1 | Col2" in tables[0].text
    # No prose in the table chunk, and no table row in any prose chunk
    assert "before" not in tables[0].text and "after" not in tables[0].text
    assert all("r0c0" not in c.text for c in result.chunks if c.chunk_type == "text")


def test_a_document_without_tables_has_only_text_chunks():
    doc = make_doc([Block("paragraph", prose(20, 12))])

    assert {c.chunk_type for c in run_chunking(doc, analysis("recursive")).chunks} == {"text"}


def test_long_table_repeats_header_in_every_part():
    doc = mixed_doc(rows=400)

    result = run_chunking(doc, analysis("recursive", chunk_overlap=0))
    parts = [c for c in result.chunks if c.chunk_type == "table"]

    assert len(parts) > 1
    assert all(part.text.startswith("Col0 | Col1 | Col2") for part in parts)
    assert all(part.tokens <= limits.HARD_MAX_CHUNK_TOKENS for part in parts)


def test_a_small_table_does_not_make_the_document_fail():
    # Table chunks are atomic: they are not counted as "too small"
    doc = make_doc(
        [Block("paragraph", prose(14, 12, f"p{i}")) if i % 2 == 0 else table(2) for i in range(9)]
    )

    result = run_chunking(doc, analysis("recursive", chunk_overlap=0))

    assert result.report["fallback_reason"] == ""
    assert sum(1 for c in result.chunks if c.chunk_type == "table") == 4


@pytest.mark.parametrize("kind", ["ocr", "image_caption"])
def test_other_kinds_become_the_chunk_type(kind):
    doc = make_doc([Block("paragraph", words(60), kind=kind)])

    chunks = run_chunking(doc, analysis("recursive")).chunks

    assert {c.chunk_type for c in chunks} == {kind}


def test_a_chunk_mixing_kinds_is_text():
    doc = make_doc([
        Block("paragraph", words(30, "a"), kind="ocr"),
        Block("paragraph", words(30, "b")),
    ])

    chunks = run_chunking(doc, analysis("single_chunk")).chunks

    assert [c.chunk_type for c in chunks] == ["text"]


def test_short_text_around_a_table_does_not_fail_the_document():
    doc = make_doc([Block("paragraph", words(12, "a")), table(2), Block("paragraph", words(12, "b"))])

    result = run_chunking(doc, analysis("recursive", chunk_overlap=0))

    assert [c.chunk_type for c in result.chunks] == ["text", "table", "text"]


@pytest.mark.parametrize("text", [
    "Name | Notes\nA | " + words(700, "long") + "\nB | short",  # a long cell
    "Left | " + words(700, "long"),  # a one-row layout table
    words(700, "head") + " | x\nA | b",  # a long header row
])
def test_a_table_row_too_long_for_one_chunk_is_split(text):
    doc = make_doc([Block("table", text)])

    chunks = run_chunking(doc, analysis("recursive", chunk_overlap=0)).chunks

    assert len(chunks) > 1
    assert all(c.tokens <= limits.HARD_MAX_CHUNK_TOKENS for c in chunks)
    assert {c.chunk_type for c in chunks} == {"table"}
    found = " ".join(c.text for c in chunks).split()
    assert set(text.split()) <= set(found)


def test_the_pieces_of_a_long_row_keep_the_header():
    doc = make_doc([Block("table", "Name | Notes\nA | " + words(700, "long"))])

    chunks = run_chunking(doc, analysis("recursive", chunk_overlap=0)).chunks

    assert all(c.text.startswith("Name | Notes\n") for c in chunks)
