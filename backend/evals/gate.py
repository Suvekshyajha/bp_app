"""Is this version's answer quality more than 20% worse than that of main? Plain code: no model decides here.

compare() gives a Verdict. Its state is FINE, WORSE, UNMEASURED (never treated as "worse") or NEW (nothing to compare
with: no run of main yet, or other questions, documents or judge).
"""

from dataclasses import dataclass, field

import runs_io

FINE, WORSE, UNMEASURED, NEW = "fine", "worse", "unmeasured", "new"
LIMIT = 0.20
SCORED = 0.80  # a measure needs this part of its scores
MORE_GUESSES = 2  # only 4 questions have no answer in the documents: one of them alone would already be 25%
WEAK = 0.5


@dataclass
class Verdict:
    state: str
    measures: list[str] = field(default_factory=list)  # which are worse, or could not be measured
    why: str = ""


def good(key: str, score: float) -> float:
    """1 is best. Noise is turned round, because 20% of 0.07 is nothing."""

    return 1 - score if key.startswith("noise") else score


def scores_of(run: dict, key: str) -> list[float]:
    return [one["scores"][key] for one in run["questions"] if one["scores"].get(key) is not None]


def means(run: dict) -> dict[str, float | None]:
    return {key: sum(found) / len(found) if (found := scores_of(run, key)) else None for key in runs_io.MEASURES}


def change(key: str, now: float | None, before: float | None) -> float | None:
    """How much better (above 0) or worse, as a part of the old score."""

    if now is None or before is None or good(key, before) == 0:
        return None

    return (good(key, now) - good(key, before)) / good(key, before)


def comparable(run: dict, before: dict | None) -> bool:
    return bool(before and before.get("finished")) and all(before.get(key) == run[key] for key in ("version", "judge", "question_set"))


def _expected(run: dict, key: str) -> int:
    """How many questions should have this score."""

    no_answer = sum(one["kind"] == runs_io.NO_ANSWER for one in run["questions"])

    return no_answer if key == "says_not_found" else len(run["questions"]) - no_answer


def compare(run: dict, before: dict | None) -> Verdict:
    if not run["finished"]:
        return Verdict(UNMEASURED, why="the evaluation is not finished")

    missing = [key for key in runs_io.MEASURES if len(scores_of(run, key)) < SCORED * _expected(run, key)]

    if missing:
        return Verdict(UNMEASURED, missing, "too many scores are missing")
    if before is None:
        return Verdict(NEW, why="there are no scores of main yet")
    if not comparable(run, before):
        return Verdict(NEW, why="the questions, the documents or the judge have changed since the scores of main")

    now, old = means(run), means(before)
    worse = [key for key in runs_io.MEASURES if key != "says_not_found"
             and (moved := change(key, now[key], old[key])) is not None and moved < -LIMIT - 1e-9]
    guesses = [sum(score < WEAK for score in scores_of(one, "says_not_found")) for one in (run, before)]

    if guesses[0] - guesses[1] >= MORE_GUESSES:
        worse.append("says_not_found")

    return Verdict(WORSE, worse) if worse else Verdict(FINE)


def mean_run(runs: list[dict]) -> dict:
    """Several finished runs of the same questions as one: the newest one's answers with the mean of each score."""

    newest = runs[-1]
    by_id = [{one["id"]: one["scores"] for one in run["questions"]} for run in runs]
    questions = []

    for one in newest["questions"]:
        scores = {}

        for key in runs_io.MEASURES:
            found = [scored[one["id"]][key] for scored in by_id if scored.get(one["id"], {}).get(key) is not None]
            scores[key] = round(sum(found) / len(found), 4) if found else None

        questions.append({**one, "scores": scores})

    return {**newest, "questions": questions}
