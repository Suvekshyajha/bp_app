"""The test set and the run files. Needs no ragas, no key and no running app."""

import json

import pytest

import runs_io

SCORES = {key: 0.5 for key in runs_io.MEASURES}


def test_every_question_is_complete():
    questions = runs_io.questions()

    assert len({one["id"] for one in questions}) == len(questions) >= 10
    assert all(one["question"].strip() and one["reference"].strip() for one in questions)
    assert 1 <= len(runs_io.corpus()) <= 5  # one question can search five documents


def test_nan_and_values_outside_the_scale_are_saved_as_the_page_reads_them():
    cleaned = runs_io.clean({**SCORES, "faithfulness": float("nan"), "context_recall": 1.0000000002, "answer_relevancy": -0.1})

    assert cleaned["faithfulness"] is None and cleaned["context_recall"] == 1 and cleaned["answer_relevancy"] == 0
    assert set(runs_io.clean({})) == set(runs_io.MEASURES)


def test_a_run_is_saved_and_read_back(tmp_path):
    run = runs_io.new_run("a note", "judge", 10)
    path = runs_io.save(run, tmp_path)

    assert path.stem == run["id"] and runs_io.RUN_ID.fullmatch(path.stem)
    assert runs_io.load(path) == run
    assert runs_io.latest(tmp_path) == run and runs_io.latest(tmp_path / "missing") is None


def test_a_save_that_fails_keeps_the_old_file(tmp_path, monkeypatch):
    run = runs_io.new_run("first", None, 10)
    path = runs_io.save(run, tmp_path)
    monkeypatch.setattr(runs_io.json, "dumps", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))

    with pytest.raises(OSError):
        runs_io.save({**run, "note": "second"}, tmp_path)

    monkeypatch.undo()
    assert json.loads(path.read_text(encoding="utf-8"))["note"] == "first"


def test_question_set_changes_with_the_corpus(tmp_path, monkeypatch):
    before = runs_io.question_set_id()
    (tmp_path / "one.md").write_text("other", encoding="utf-8")
    monkeypatch.setattr(runs_io, "CORPUS", tmp_path)

    assert runs_io.question_set_id() != before


def test_the_page_accepts_what_is_saved_here(tmp_path, monkeypatch):
    """The orchestrator reads these files with its own code: this keeps the two in step."""

    import importlib.util
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "orchestrator" / "quality_runs.py"
    spec = importlib.util.spec_from_file_location("quality_runs", source)
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    monkeypatch.setenv("QUALITY_RUNS_DIR", str(tmp_path))

    run = runs_io.new_run("", "judge", 1)
    run["questions"].append(runs_io.row({"id": "a", "question": "q", "reference": "r"}, "answer", [{"document": "d.md", "text": "t"}]))
    run["questions"][0]["scores"] = runs_io.clean({**SCORES, "noise_relevant": None})
    runs_io.save(run, tmp_path)

    assert tuple(reader.MEASURES) == tuple(runs_io.MEASURES)
    assert [one["done"] for one in reader.listed()] == [1]


def test_a_file_that_is_being_read_is_tried_again(tmp_path, monkeypatch):
    """Windows refuses to replace a file while the Quality page reads it."""

    replace, tries = runs_io.os.replace, []

    def busy(*paths):
        tries.append(paths)
        if len(tries) < 3:
            raise PermissionError("in use")
        replace(*paths)

    monkeypatch.setattr(runs_io.os, "replace", busy)
    monkeypatch.setattr(runs_io.time, "sleep", lambda _s: None)

    assert runs_io.save(runs_io.new_run("", None, 1), tmp_path).exists()
