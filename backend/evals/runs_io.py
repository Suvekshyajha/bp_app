"""The test set (questions.json, corpus/) and the run files that the Quality page reads.

A run file holds invented questions, the app's answers and the AI judge's scores, never a key or an address. The
orchestrator reads it with quality_runs.py: a change of the format needs a new VERSION in both.
"""

import hashlib
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORPUS = HERE / "corpus"
QUESTIONS = HERE / "questions.json"
RUNS = HERE / "runs"

VERSION = 1
MEASURES = ("faithfulness", "answer_relevancy", "context_precision", "context_recall", "noise_relevant", "noise_irrelevant")
RUN_ID = re.compile(r"\d{8}-\d{6}")


def questions() -> list[dict]:
    return json.loads(QUESTIONS.read_text(encoding="utf-8"))


def corpus() -> list[Path]:
    return sorted(CORPUS.glob("*.md"))


def question_set_id() -> str:
    """Changes with every question and document: two runs are only comparable when it is the same."""

    found = hashlib.sha256()

    for path in [QUESTIONS, *corpus()]:
        found.update(path.read_text(encoding="utf-8").encode())  # read as text, so line endings do not count

    return found.hexdigest()[:12]


def clean(scores: dict) -> dict:
    """Every measure, as a number from 0 to 1 or None. A judge may give NaN (nothing to score)."""

    found = {}

    for key in MEASURES:
        score = scores.get(key)
        missing = score is None or math.isnan(score)
        found[key] = None if missing else round(min(max(float(score), 0.0), 1.0), 4)

    return found


def new_run(note: str, judge: str | None, total: int) -> dict:
    now = datetime.now(timezone.utc)

    return {
        "version": VERSION, "id": now.strftime("%Y%m%d-%H%M%S"), "started": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "finished": False,
        "note": note, "judge": judge, "question_set": question_set_id(), "total": total, "questions": [],
    }


def row(question: dict, answer: str, contexts: list[dict]) -> dict:
    return {**{key: question[key] for key in ("id", "question", "reference")}, "answer": answer, "contexts": contexts, "scores": clean({}), "scored": False}


def save(run: dict, folder: Path | None = None) -> Path:
    """Written beside the old file first, so a stop in the middle never leaves half a run."""

    folder = folder or RUNS
    path = folder / f"{run['id']}.json"
    text = json.dumps(run, ensure_ascii=False, indent=1)
    folder.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_suffix(".tmp")
    unfinished.write_text(text, encoding="utf-8")

    for tries_left in reversed(range(10)):
        try:
            os.replace(unfinished, path)
            break
        except PermissionError:  # Windows, while the Quality page is reading the file
            if not tries_left:
                raise
            time.sleep(0.2)

    return path


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def latest(folder: Path | None = None) -> dict | None:
    paths = [path for path in (folder or RUNS).glob("*.json") if RUN_ID.fullmatch(path.stem)]

    return load(max(paths, key=lambda one: one.stem)) if paths else None
