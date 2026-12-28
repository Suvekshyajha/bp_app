"""An administrator's own judgement of the answers in a quality run, and how often the AI judge agrees.

The AI's scores of an answer are sent only once that administrator has judged it, so they cannot influence them.
"""

from typing import Literal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from auth import _now
from models import QualityReview

Verdict = Literal["yes", "partly", "no"]
VERDICTS = {"yes": 1.0, "partly": 0.5, "no": 0.0}

# What the person is asked, and the AI score that asks nearly the same. "correct" has none: no Ragas score is that
ASKED = {"correct": None, "grounded": "faithfulness", "relevant": "answer_relevancy", "found": "context_recall"}

# With fewer scored answers than this, an average gives the single scores away
FEW = 3

# How far an AI score may be from the person's answer and still count as the same opinion
CLOSE = 0.35


class Review(BaseModel):
    correct: Verdict
    grounded: Verdict
    relevant: Verdict
    found: Verdict


def _plain(row: QualityReview) -> dict:
    return {key: getattr(row, key) for key in ASKED}


def save(db: Session, admin_id: str, run_id: str, question_id: str, review: Review) -> None:
    """Judging again replaces the first judgement."""

    db.merge(QualityReview(run_id=run_id, question_id=question_id, admin_id=admin_id, at=_now(), **review.model_dump()))
    db.commit()


def agreement(pairs: list[tuple[str, float | None]]) -> dict:
    both = [(VERDICTS[said], score) for said, score in pairs if score is not None]

    return {"compared": len(both), "agree": sum(abs(said - score) <= CLOSE for said, score in both)}


def summaries(db: Session, admin_id: str, runs: list[dict]) -> list[dict]:
    """Each run without its questions, with what has been judged by hand in it."""

    rows = db.query(QualityReview).filter(QualityReview.run_id.in_([run["id"] for run in runs])).all()

    return [_summary(admin_id, run, [row for row in rows if row.run_id == run["id"]]) for run in runs]


def _summary(admin_id: str, run: dict, rows: list[QualityReview]) -> dict:
    scores = {one["id"]: one["scores"] for one in run["questions"]}
    # Only this administrator's own: another's opinion would influence them too. The file may have changed since
    rows = [row for row in rows if row.admin_id == admin_id and row.question_id in scores]
    hidden = len(rows) < len(scores) and any(0 < one["scored"] < FEW for one in run["means"].values())

    return {
        **{key: value for key, value in run.items() if key != "questions"},
        "means": {key: {**one, "mean": None if hidden else one["mean"]} for key, one in run["means"].items()},
        "hidden": hidden,
        "reviewed": len(rows),
        "reviews": {key: {verdict: sum(getattr(row, key) == verdict for row in rows) for verdict in VERDICTS} for key in ASKED},
        "agreement": {
            key: agreement([(getattr(row, key), scores[row.question_id][measure]) for row in rows])
            for key, measure in ASKED.items() if measure
        },
    }


def detail(db: Session, admin_id: str, run: dict) -> dict:
    """One run with its questions, the scores only where this administrator has judged."""

    rows = db.query(QualityReview).filter(QualityReview.run_id == run["id"]).all()
    mine = {row.question_id: _plain(row) for row in rows if row.admin_id == admin_id}

    return {**_summary(admin_id, run, rows), "questions": [_shown(one, mine.get(one["id"])) for one in run["questions"]]}


def _shown(question: dict, review: dict | None) -> dict:
    return {**question, "review": review, "scores": question["scores"] if review else None}
