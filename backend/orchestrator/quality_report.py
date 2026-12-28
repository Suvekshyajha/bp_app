"""One quality run as a report for a reader who did not run it: what was asked, what was expected, what the app
answered, every score, and how the test works. The page and the PDF (quality_pdf.py) are made from the same report.

Unlike the rest of the page it holds the AI judge's scores of answers that are not judged by hand yet, so it is only
sent when an administrator opens it. Every sentence is worked out here from the scores; no model writes any of it.
"""

from sqlalchemy.orm import Session

import quality_reviews
from quality_runs import MEASURES, means

# The same words as in frontend/src/services/quality.ts (a test compares them)
NAMES = {
    "faithfulness": ("Faithfulness", "Does the answer stick to the documents?"),
    "answer_relevancy": ("Answer relevancy", "Does it answer the question?"),
    "answer_accuracy": ("Answer accuracy", "Does it agree with the right answer?"),
    "context_precision": ("Context precision", "Are the useful passages ranked first?"),
    "context_recall": ("Context recall", "Did the search find everything needed?"),
    "noise_relevant": ("Noise, useful passages", "How often it gets things wrong from useful passages"),
    "noise_irrelevant": ("Noise, unrelated passages", "How often unrelated passages mislead it"),
    "found": ("Found", "Are the passages with the right answer among those found?"),
    "cited": ("Cited", "Does the answer name those passages?"),
    "says_not_found": ("Says there is no answer", "Does it say so when the documents hold none?"),
}
WEAK = 0.5  # a score on the wrong side of the middle of the scale is worth a look


def lower_is_better(key: str) -> bool:
    return key.startswith("noise")


def _good(key: str, score: float) -> float:
    return 1 - score if lower_is_better(key) else score


def weak_scores(scores: dict) -> list[str]:
    return [key for key in MEASURES if scores[key] is not None and _good(key, scores[key]) < WEAK]


def _names(keys: list[str], run: dict) -> str:
    return " and ".join(f"{NAMES[key][0]} ({run['means'][key]['mean']:.2f})" for key in keys)


def _findings(run: dict, review: dict) -> list[str]:
    questions, found = run["questions"], []
    good = {key: _good(key, one["mean"]) for key, one in run["means"].items() if one["mean"] is not None}

    if good:
        best, worst = max(good.values()), min(good.values())
        found.append(f"Closest to the best possible score: {_names([key for key in good if good[key] == best], run)}.")

        if worst < best:
            found.append(f"Furthest from it: {_names([key for key in good if good[key] == worst], run)}.")

        weak = [one for one in questions if weak_scores(one["scores"])]
        found.append(
            f"{len(weak)} of {len(questions)} answers have at least one weak score (below {WEAK}, or above {WEAK} for noise). They are marked in the table of questions."
            if weak else f"No answer has a weak score (below {WEAK}, or above {WEAK} for noise).")

    if review["reviewed"]:
        said = review["reviews"]["correct"]
        found.append(f"A person judged {review['reviewed']} of {len(questions)} answers by hand: {said['yes']} correct, {said['partly']} partly correct, {said['no']} not correct.")
    else:
        found.append("No answer has been judged by hand yet, so no person has checked the AI judge's scores.")

    return found


def _kinds(run: dict) -> list[dict]:
    """The averages of each kind of question, in the order the kinds were asked."""

    groups: dict[str, list[dict]] = {}

    for one in run["questions"]:
        if one["kind"]:
            groups.setdefault(one["kind"], []).append(one)

    return [{"kind": kind, "questions": len(ones), "means": {key: one["mean"] for key, one in means(ones).items()}} for kind, ones in groups.items()]


def _method(run: dict, documents: list[str]) -> list[str]:
    asked = f"{len(run['questions'])} questions were asked in new chats of the running app. The search found passages in {len(documents)} invented documents. No user's chat or document was used."

    counted = [
        "The questions are of different kinds, so that not only easy ones count: some are asked in other words than the document's, need two documents or a sum, start from a wrong assumption, or meet documents that disagree.",
        "Found and Cited are counted by the program, without AI, from the passages that were chosen beforehand as the place of the right answer.",
    ] if "found" in run["measures"] else []

    if any(one["scores"]["says_not_found"] is not None for one in run["questions"]):
        counted.append("Some questions have no answer in the documents. They are only checked for saying so, and count in no other score.")

    if not run["judge"]:
        return [asked, *counted, "The answers were collected without an AI judge, so there are no scores."]

    return [
        asked,
        f"Another AI model ({run['judge']}) compared each answer with the passages the search found and with the right answer, which was written beforehand. The scores are those of the Ragas method, from 0 to 1.",
        *counted,
    ]


def _limits(run: dict) -> list[str]:
    limits = [f"{len(run['questions'])} questions are a small test: one answer more or less moves an average clearly."]

    if run["judge"]:
        limits += [
            "The AI judge makes mistakes. A weak score is a reason to read the answer, not proof that it is wrong.",
            "Context precision can be low for a question with two parts: the judge may call a passage not useful when it holds only one of them.",
        ]

    if _kinds(run):
        limits.append("A kind has only a few questions, so its averages show where to look and prove nothing.")

    if not run["finished"]:
        limits.append("This run is not finished, so some answers or scores are missing.")

    return limits


def build(db: Session, admin_id: str, run: dict) -> dict:
    detail = quality_reviews.detail(db, admin_id, run)
    reviews = {one["id"]: one["review"] for one in detail["questions"]}
    documents = sorted({passage["document"] for one in run["questions"] for passage in one["contexts"]})

    return {
        **detail, "means": run["means"], "hidden": False, "documents": documents, "kinds": _kinds(run),
        "findings": _findings(run, detail), "method": _method(run, documents), "limits": _limits(run),
        "questions": [{**one, "review": reviews[one["id"]], "weak": weak_scores(one["scores"])} for one in run["questions"]],
    }
