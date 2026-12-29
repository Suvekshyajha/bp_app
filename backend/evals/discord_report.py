"""Sends the report of a finished run to a Discord channel: a short message with the key scores, then the whole report
as a PDF (report_pdf.py) with all scores, every answer and the corpus.

    python discord_report.py                     # send the newest run
    python discord_report.py 20261228-093126     # send this one
    python discord_report.py --show              # send nothing: print the message and save the PDF in runs/

ci_run.py sends a whole finished run by itself, only on GitHub and only for a pull request into main. Only invented
questions, documents and answers are sent. Whoever has the webhook's address can write in the channel, so it stands in
.env or in a GitHub secret and is never printed.
"""

import argparse
import asyncio
import json
import os
import re
import sys
import textwrap
from pathlib import Path

import httpx

import gate
import report_pdf
import runs_io
from report_words import MEANING, NAMES, low_averages, moved_text, verdict_text, weak_of, weak_questions

# The scores in the message, three in a row; the PDF has all of them
KEY = ("faithfulness", "answer_relevancy", "answer_accuracy", "context_precision", "context_recall", "says_not_found")
GREEN, AMBER, RED = 0x159B75, 0xE0A526, 0xDC525D
WEBHOOK = re.compile(r"https://(?:(?:canary|ptb)\.)?(?:discord|discordapp)\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+")


class NotSent(Exception):
    """The report did not arrive. The text can be shown: it never holds the webhook's address."""


def earlier(run: dict, folder: Path | None = None) -> dict | None:
    """The newest finished run before this one that can be compared: the same judge, questions and documents."""

    for path in sorted((folder or runs_io.RUNS).glob("*.json"), reverse=True):
        if not runs_io.RUN_ID.fullmatch(path.stem) or path.stem >= run["id"]:
            continue

        try:
            other = runs_io.load(path)
        except (OSError, ValueError):
            continue

        if gate.comparable(run, other):
            return other

    return None


def _plain(text: str) -> str:
    """Text inside a Discord message: its signs for bold, links, mentions and code are shown as they are."""

    return re.sub(r"([\\`*_~|<>\[\]()#@])", r"\\\1", " ".join(text.split()))


def summary(run: dict, before: dict | None, verdict: gate.Verdict | None = None) -> dict:
    """The message itself, short enough to read on a phone."""

    verdict = verdict or gate.compare(run, before)
    before = before if gate.comparable(run, before) else None
    now, old = gate.means(run), gate.means(before) if before else {}
    low, weak = low_averages(run), weak_questions(run)
    head, sentence = verdict_text(verdict, low)
    colour = RED if verdict.state == gate.WORSE else AMBER if low or verdict.state == gate.UNMEASURED else GREEN
    text = [f"**{head}.** {sentence}", f"{len(run['questions']) - len(weak)} of {len(run['questions'])} answers have no weak score."]
    text.append(f"Compared with the run of {before['started'][:10]}. Scores go from 0 to 1." if before else "Scores go from 0 to 1.")
    fields = []

    for key in KEY:
        if now[key] is not None:
            moved = gate.change(key, now[key], old.get(key))
            fields.append({"name": NAMES[key], "value": f"**{now[key]:.2f}**" + ("" if moved is None else f" ({moved_text(moved)})") + f"\n{MEANING[key]}", "inline": True})

    if weak:
        shown = [f"{number}. {textwrap.shorten(_plain(one['question']), 110, placeholder=' …')}\n{', '.join(f'{NAMES[key]} {one['scores'][key]:.2f}' for key in weak_of(one)[:2])}"
                 for number, one in enumerate(weak[:3], start=1)]
        more = f"\nAnd {len(weak) - 3} more in the report." if len(weak) > 3 else ""
        fields.append({"name": "Answers to read first", "value": "\n".join(shown) + more})

    request = pull_request()

    if request:
        fields.append({"name": "Pull request", "value": request})

    return {
        "title": "InfoMate answer quality report", "color": colour, "timestamp": run["started"], "description": "\n".join(text), "fields": fields,
        "footer": {"text": f"Scored with Ragas. Judge: {run['judge'] or 'none'}. Run {run['id']}"[:2048]},
    }


def document(run: dict, before: dict | None, verdict: gate.Verdict | None = None) -> bytes:
    verdict = verdict or gate.compare(run, before)

    return report_pdf.make(run, before if gate.comparable(run, before) else None, verdict, runs_io.corpus(), pull_request())


def pull_request() -> str | None:
    """The address of the pull request into main that GitHub is checking now, or None anywhere else."""

    number = re.fullmatch(r"refs/pull/(\d+)/merge", os.getenv("GITHUB_REF", ""))

    if os.getenv("GITHUB_EVENT_NAME") != "pull_request" or os.getenv("GITHUB_BASE_REF") != "main" or not number:
        return None

    return f"https://github.com/{os.getenv('GITHUB_REPOSITORY', '')}/pull/{number[1]}"


def address() -> str:
    found = os.getenv("EVAL_DISCORD_WEBHOOK", "").strip()

    if found and not WEBHOOK.fullmatch(found):
        raise NotSent("EVAL_DISCORD_WEBHOOK is not the address of a Discord webhook (https://discord.com/api/webhooks/...).")

    return found


async def send(run: dict, url: str, before: dict | None = None, verdict: gate.Verdict | None = None, transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Two messages: in one, Discord would show the file above the scores."""

    try:
        made, problem = document(run, before, verdict), ""
    except Exception as error:  # the scores matter more than their PDF
        made, problem = None, type(error).__name__

    async with httpx.AsyncClient(timeout=30, transport=transport) as client:
        await _post(client, url, {"embeds": [summary(run, before, verdict)]}, {})

        if made is None:
            raise NotSent(f"The scores arrived, but the PDF could not be made ({problem}).")

        await _post(client, url, {"content": "**Full report:** all scores, every answer and the corpus."}, {f"InfoMate-answer-quality-{run['id']}.pdf": made})


async def _post(client: httpx.AsyncClient, url: str, message: dict, files: dict[str, bytes]) -> None:
    body = {"username": "InfoMate quality", "allowed_mentions": {"parse": []}, **message}
    parts = {f"files[{at}]": (name, made, "application/pdf") for at, (name, made) in enumerate(files.items())}

    if files:
        body["attachments"] = [{"id": at, "filename": name} for at, name in enumerate(files)]

    for tries_left in (2, 1, 0):
        try:
            # wait=true: without it Discord does not say when a message was not saved
            sent = {"data": {"payload_json": json.dumps(body)}, "files": parts} if files else {"json": body}
            answer = await client.post(url, params={"wait": "true"}, **sent)
        except httpx.HTTPError as error:  # its own text may name the address
            raise NotSent(f"Discord could not be reached ({type(error).__name__}).") from None

        if answer.status_code != 429 or not tries_left:
            break

        try:
            seconds = float(answer.json()["retry_after"])
        except (ValueError, KeyError, TypeError):
            seconds = 5.0

        await asyncio.sleep(min(max(seconds, 0.0), 60.0))

    if answer.status_code in (401, 404):
        raise NotSent("Discord does not know this webhook: it was deleted, or the address is not complete.")
    if answer.status_code != 200:
        raise NotSent(f"Discord refused the report (HTTP {answer.status_code}).")


async def send_when_wanted(run: dict, before: dict | None, verdict: gate.Verdict) -> None:
    """After an evaluation, for a pull request into main and nothing else. A report that does not arrive never fails the evaluation: its scores are saved."""

    if not pull_request():
        return

    try:
        url = address()

        # A try with a few questions is not news
        if url and run["finished"] and run["judge"] and "/" not in run["question_set"]:
            await send(run, url, before, verdict)
            print("The report was sent to Discord.")
    except NotSent as problem:
        print(f"The report was not sent: {problem} Send it later with: python discord_report.py {run['id']}")


def main(options) -> int:
    if options.run and not runs_io.RUN_ID.fullmatch(options.run):
        sys.exit("A run is named like 20261228-093126.")

    path = runs_io.RUNS / f"{options.run}.json"

    if options.run and not path.is_file():
        sys.exit("There is no such run.")

    run = runs_io.load(path) if options.run else runs_io.latest()

    if run is None:
        sys.exit("There is no run yet.")
    if run["version"] != runs_io.VERSION:
        sys.exit("That run was saved by an older version of the test.")

    if options.show:
        before = earlier(run)
        found = summary(run, before)
        print(found["title"], found["description"], *(f"\n{one['name']}\n{one['value']}" for one in found["fields"]), found["footer"]["text"], sep="\n")
        target = runs_io.RUNS / f"{run['id']}.pdf"
        target.write_bytes(document(run, before))
        print(f"\nThe PDF: {target}")
        return 0

    url = address()

    if not url:
        sys.exit("EVAL_DISCORD_WEBHOOK is empty in backend/evals/.env.")

    asyncio.run(send(run, url, earlier(run)))
    print("Sent.")

    return 0


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", nargs="?", help="the run's name; the newest when left out")
    parser.add_argument("--show", action="store_true", help="print the message, save the PDF in runs/ and send nothing")

    try:
        sys.exit(main(parser.parse_args()))
    except NotSent as problem:
        sys.exit(str(problem))
