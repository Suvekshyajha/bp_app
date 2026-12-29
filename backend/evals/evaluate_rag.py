"""Scores the app's answers about documents, for the administrator's Quality page.

    python evaluate_rag.py                       # ask every question, then score the answers
    python evaluate_rag.py --note "new reranking"
    python evaluate_rag.py --no-judge            # only collect the answers, to judge them by hand
    python evaluate_rag.py --resume              # go on with the newest run (also: score a --no-judge run)
    python evaluate_rag.py --again               # a new run with the newest run's answers, for another judge
    python evaluate_rag.py --limit 2             # a short try

The app must be running, unless every answer is already saved. The questions and the documents are invented (questions.json, corpus/); no user's chat is
read. All answers come first, then the scores, and the run is saved after every question.
"""

import argparse
import asyncio
import os
import sys

import discord_report
import runs_io
from app_client import AppClient, AppError, is_this_machine
from judge import SetupError, Unavailable, build


def passage(part: dict) -> str:
    """A passage as the judge reads it. With its file name, as the app's model gets it: without one the judge cannot
    tell the manual of one lamp from the questions about another."""

    return f"[{part['document']}]\n{part['text']}"


def _chosen(options) -> list[dict]:
    questions = runs_io.questions()

    if options.only:
        questions = [one for one in questions if one["id"] == options.only]

        if not questions:
            sys.exit(f"No question has the id {options.only}.")

    return questions[:options.limit]


def _start(options, model: str | None) -> tuple[dict, list[dict]]:
    """A new run, or the newest one to go on with, and its questions."""

    if options.again:
        return _again(options, model)

    if not options.resume:
        chosen = _chosen(options)
        run = runs_io.new_run(options.note, model, len(chosen))

        if len(chosen) < len(runs_io.questions()):  # a part of the test is not compared with the whole test
            run["question_set"] += "/" + ",".join(one["id"] for one in chosen)

        return run, chosen

    if options.limit or options.only or options.note:
        sys.exit("--resume goes on with the newest run as it was: leave out --limit, --only and --note.")

    run = runs_io.latest()

    if run is None:
        sys.exit("There is no run to go on with.")

    whole, _, part = run["question_set"].partition("/")

    if whole != runs_io.question_set_id():
        sys.exit("The questions or documents have changed since that run. Start a new one.")

    if model and run["judge"] not in (None, model):
        sys.exit(f"That run has another judge ({run['judge']}). Start a new one, or set the same EVAL_JUDGE_MODEL.")

    run["judge"] = model or run["judge"]

    return run, [one for one in runs_io.questions() if not part or one["id"] in part.split(",")]


def _again(options, model: str | None) -> tuple[dict, list[dict]]:
    """A new run with the answers of the newest one and no scores. The old run keeps its own."""

    if options.resume or options.limit or options.only or not model:
        sys.exit("--again scores the newest run's answers anew: leave out --resume, --limit, --only and --no-judge.")

    old = runs_io.latest()

    if old is None or len(old["questions"]) < old["total"]:
        sys.exit("The newest run does not have all of its answers yet. Go on with --resume first.")

    if old["question_set"].partition("/")[0] != runs_io.question_set_id():
        sys.exit("The questions or documents have changed since that run. Start a new one.")

    run = runs_io.new_run(options.note or f"Same answers as {old['id']}", model, old["total"])
    run["question_set"] = old["question_set"]
    run["questions"] = [{**one, "scores": runs_io.clean(runs_io.counted(one["sources"], one["answer"], one["contexts"])), "scored": False} for one in old["questions"]]

    return run, []


async def evaluate(options, app, judge, login=None) -> int:
    run, questions = _start(options, judge.model if judge else None)
    done = {one["id"] for one in run["questions"]}
    missing = [one for one in questions if one["id"] not in done]
    run["finished"] = False

    try:
        if missing:
            if login:
                await login()

            documents = await app.ensure_documents(runs_io.corpus())

            for number, question in enumerate(missing, start=1):
                print(f"asking {number}/{len(missing)}: {question['id']}")
                answer = await app.ask(question["question"], [documents[name] for name in runs_io.SETS[question["set"]]])
                if not answer.contexts:
                    print("    no passages: the search found nothing for this question")
                run["questions"].append(runs_io.row(question, answer.text, answer.contexts))
                runs_io.save(run)
                await asyncio.sleep(options.delay)

        for number, one in enumerate(run["questions"], start=1):
            if judge is None or one["scored"]:
                continue

            print(f"scoring {number}/{len(run['questions'])}: {one['id']}")

            if one["kind"] == runs_io.NO_ANSWER:
                judged = await judge.says_not_found(one["question"], one["answer"])
            else:
                judged = await judge.score(one["question"], one["answer"], one["reference"], [passage(part) for part in one["contexts"]])

            one["scores"] = runs_io.clean({**one["scores"], **judged})
            one["scored"] = True
            runs_io.save(run)
    except (AppError, Unavailable) as problem:
        print(f"\nStopped: {problem} What is done is saved; go on later with --resume.")
        return 1

    run["finished"] = run["judge"] is None or all(one["scored"] for one in run["questions"])
    runs_io.save(run)
    _report(run)

    return 0


def _report(run: dict) -> None:
    print(f"\nRun {run['id']}: {len(run['questions'])} answers. Open the Quality page to see them and judge them by hand.")

    for key in runs_io.MEASURES if run["judge"] else ("found", "cited"):
        scores = [one["scores"][key] for one in run["questions"] if one["scores"][key] is not None]
        way = "lower is better" if key.startswith("noise") else "higher is better"
        print(f"  {key:18} {sum(scores) / len(scores):.2f}  ({way}, {len(scores)} scored)" if scores else f"  {key:18} not scored")


async def main(options) -> int:
    address = os.getenv("EVAL_APP_URL", "").strip() or "http://127.0.0.1:8000"
    email, password = os.getenv("EVAL_EMAIL", "").strip(), os.getenv("EVAL_PASSWORD", "")

    if not is_this_machine(address) and not options.remote:
        sys.exit(f"{address} is not this machine, and the password would go there. Add --remote if that is meant.")

    if not email or not password:
        sys.exit("EVAL_EMAIL and EVAL_PASSWORD are needed in backend/evals/.env.")

    judge = None if options.no_judge else build()
    app = AppClient(address, os.getenv("EVAL_ORIGIN", "").strip() or "http://localhost:5173")
    result = await evaluate(options, app, judge, lambda: app.login(email, password))

    if judge:
        print(f"The judge used {judge.usage['calls']} calls and {judge.usage['tokens']} tokens.")

    if result == 0:
        await discord_report.send_when_wanted(runs_io.latest())

    return result


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--note", default="", help="what is different in this run, shown on the page")
    parser.add_argument("--limit", type=int, help="only the first N questions")
    parser.add_argument("--only", metavar="ID", help="only this question")
    parser.add_argument("--resume", action="store_true", help="go on with the newest run")
    parser.add_argument("--again", action="store_true", help="score the newest run's answers in a new run, with another judge")
    parser.add_argument("--no-judge", action="store_true", help="collect the answers without AI scores")
    parser.add_argument("--remote", action="store_true", help="allow an app that is not on this machine")
    parser.add_argument("--delay", type=float, default=8.0, help="seconds between two questions")

    try:
        sys.exit(asyncio.run(main(parser.parse_args())))
    except (AppError, SetupError) as problem:
        sys.exit(str(problem))
    except KeyboardInterrupt:
        sys.exit("\nStopped. What is done is saved; go on with --resume.")
