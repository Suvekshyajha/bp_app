"""The runs of backend/evals/evaluate_rag.py, read from their files for the administrator's Quality page.

A run is one JSON file: invented questions about invented documents, the app's answers and the AI judge's scores.
The command writes them and has no access to this service or its database. A file that is not such a run (half
written, an older format, something else) is left out, so it can never break the page.
"""

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

VERSION = 1  # the same number as in backend/evals/runs_io.py
MEASURES = ("faithfulness", "answer_relevancy", "context_precision", "context_recall", "noise_relevant", "noise_irrelevant")
RUN_ID = re.compile(r"\d{8}-\d{6}")  # also keeps a run id from ever being a path
MAX_RUNS = 20
MAX_BYTES = 2_000_000


def folder() -> Path:
    given = os.getenv("QUALITY_RUNS_DIR", "").strip()

    return Path(given) if given else Path(__file__).resolve().parent.parent / "evals" / "runs"


def _is_score(value) -> bool:
    return value is None or (isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1)


def _question(raw: dict) -> dict:
    texts = {key: raw[key] for key in ("id", "question", "answer", "reference")}
    contexts = [{"document": one["document"], "text": one["text"]} for one in raw["contexts"]]
    scores = {key: raw["scores"][key] for key in MEASURES}

    if not all(isinstance(text, str) for text in [*texts.values(), *(text for one in contexts for text in one.values())]):
        raise ValueError("text")

    if not all(_is_score(score) for score in scores.values()):
        raise ValueError("score")

    return {**texts, "contexts": contexts, "scores": scores}


def _read(path: Path) -> dict | None:
    """The run in this file with only the fields the page knows, or None."""

    try:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("size")

        raw = json.loads(path.read_text(encoding="utf-8"))

        if raw["version"] != VERSION:
            raise ValueError("version")

        datetime.fromisoformat(raw["started"])
        run = {key: raw[key] for key in ("started", "finished", "note", "judge", "question_set", "total")}
        kinds = {"finished": bool, "note": str, "judge": (str, type(None)), "question_set": str, "total": int}

        if not all(isinstance(run[key], kind) for key, kind in kinds.items()):
            raise ValueError("field")

        questions = [_question(one) for one in raw["questions"]]

        if len({one["id"] for one in questions}) != len(questions):
            raise ValueError("ids")

        json.dumps([run, questions], ensure_ascii=False).encode()  # half a character could not be sent to the page
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        logger.warning("A quality run was left out: run=%s reason=%s", path.stem, type(error).__name__)
        return None

    return {"id": path.stem, **run, "done": len(questions), "means": _means(questions), "questions": questions}


def _means(questions: list[dict]) -> dict:
    """A score that is missing is left out, never counted as 0."""

    found = {}

    for key in MEASURES:
        scores = [one["scores"][key] for one in questions if one["scores"][key] is not None]
        found[key] = {"mean": round(sum(scores) / len(scores), 4) if scores else None, "scored": len(scores)}

    return found


def listed() -> list[dict]:
    """The runs, newest first."""

    try:
        paths = [path for path in folder().glob("*.json") if RUN_ID.fullmatch(path.stem)]
    except OSError:
        return []

    runs: list[dict] = []

    for path in sorted(paths, key=lambda one: one.stem, reverse=True):
        run = _read(path)

        if run is not None:
            runs.append(run)

        if len(runs) == MAX_RUNS:
            break

    return runs


def one(run_id: str) -> dict | None:
    return _read(folder() / f"{run_id}.json") if RUN_ID.fullmatch(run_id) else None
