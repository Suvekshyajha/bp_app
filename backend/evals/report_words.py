"""The words and the order that the Discord message and the PDF share. Plain code: no model writes any of it."""

import gate
import runs_io

# The same words as on the Quality page (a test compares them with quality_report.py)
NAMES = {
    "faithfulness": "Faithfulness",
    "answer_relevancy": "Answer relevancy",
    "answer_accuracy": "Answer accuracy",
    "context_precision": "Context precision",
    "context_recall": "Context recall",
    "noise_relevant": "Noise, useful passages",
    "noise_irrelevant": "Noise, unrelated passages",
    "found": "Found",
    "cited": "Cited",
    "says_not_found": "Says there is no answer",
}
MEANING = {
    "faithfulness": "Does the answer stick to the documents?",
    "answer_relevancy": "Does it answer the question?",
    "answer_accuracy": "Does it agree with the right answer?",
    "context_precision": "Are the useful passages ranked first?",
    "context_recall": "Did the search find everything needed?",
    "noise_relevant": "How often it gets things wrong from useful passages. Lower is better.",
    "noise_irrelevant": "How often unrelated passages mislead it. Lower is better.",
    "found": "Are the passages with the right answer among those found?",
    "cited": "Does the answer name those passages?",
    "says_not_found": "Does it say so when the documents hold no answer?",
}


def moved_text(part: float) -> str:
    return "same" if abs(part) < 0.005 else f"{part:+.0%}"


def weak_of(one: dict) -> list[str]:
    """The scores of a question that are on the wrong side of the middle."""

    return [key for key in runs_io.MEASURES if one["scores"].get(key) is not None and gate.good(key, one["scores"][key]) < gate.WEAK]


def _worst_first(one: dict) -> tuple:
    """A wrong or made-up answer comes before a search that only put its passages in a bad order."""

    said = [one["scores"][key] for key in ("answer_accuracy", "says_not_found", "faithfulness") if one["scores"].get(key) is not None]

    return min(said, default=1.0), -len(weak_of(one))


def weak_questions(run: dict) -> list[dict]:
    return sorted((one for one in run["questions"] if weak_of(one)), key=_worst_first)


def low_averages(run: dict) -> list[str]:
    return [key for key, mean in gate.means(run).items() if mean is not None and gate.good(key, mean) < gate.WEAK]


def verdict_text(verdict: gate.Verdict, low: list[str] = ()) -> tuple[str, str]:
    """The result in a few words, and one sentence about it."""

    names = ", ".join(NAMES[key] for key in verdict.measures)

    if verdict.state == gate.WORSE:
        return "Worse than main", f"More than 20% worse: {names}."
    if verdict.state == gate.UNMEASURED:
        return "Could not be measured", f"{verdict.why[:1].upper()}{verdict.why[1:]}" + (f": {names}." if names else ".")

    head, text = ("First result", f"Nothing to compare with: {verdict.why}.") if verdict.state == gate.NEW else ("Passed", "No score fell by more than 20%.")

    return head, text + (f" Low average: {', '.join(NAMES[key] for key in low)}." if low else "")
