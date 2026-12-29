"""Sends the report of a finished run to a Discord channel: first a short summary with the scores,
then two text files, the answers and the corpus.

    python discord_report.py                     # send the newest run
    python discord_report.py 20261228-093126     # send this one
    python discord_report.py --show              # only print what would be sent

evaluate_rag.py sends a whole finished run by itself only on GitHub, for a pull request into main. Discord shows a file as a
code box that opens with "Expand". Only invented questions, documents and answers are sent. Whoever has the webhook's
address can write in the channel, so it stands in .env or in a GitHub secret and is never printed.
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
SHORT = {"noise_relevant": "Noise, useful", "noise_irrelevant": "Noise, unrelated", "says_not_found": "Says no answer"}
MEANING = {
    "faithfulness": "does the answer stick to the documents?",
    "answer_relevancy": "does it answer the question?",
    "answer_accuracy": "does it agree with the right answer?",
    "context_precision": "are the useful passages ranked first?",
    "context_recall": "did the search find everything needed?",
    "noise_relevant": "how often it gets things wrong from useful passages (lower is better)",
    "noise_irrelevant": "how often unrelated passages mislead it (lower is better)",
    "found": "are the passages with the right answer among those found?",
    "cited": "does the answer name those passages?",
    "says_not_found": "does it say so when the documents hold no answer?",
}
WEAK = 0.5
MUCH_WORSE = 0.20
GREEN, AMBER, RED = 0x159B75, 0xE0A526, 0xDC525D
WEBHOOK = re.compile(r"https://(?:(?:canary|ptb)\.)?(?:discord|discordapp)\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+")
WIDTH = 92


class NotSent(Exception):
    """The report did not arrive. The text can be shown: it never holds the webhook's address."""


def _good(key: str, score: float) -> float:
    return 1 - score if key.startswith("noise") else score


def means(run: dict) -> dict[str, float | None]:
    found = {}

    for key in runs_io.MEASURES:
        scores = [one["scores"][key] for one in run["questions"] if one["scores"].get(key) is not None]
        found[key] = sum(scores) / len(scores) if scores else None

    return found


def earlier(run: dict, folder: Path | None = None) -> dict | None:
    """The newest finished run before this one that can be compared: the same judge, questions and documents."""

    for path in sorted((folder or runs_io.RUNS).glob("*.json"), reverse=True):
        if not runs_io.RUN_ID.fullmatch(path.stem) or path.stem >= run["id"]:
            continue

        try:
            other = runs_io.load(path)
        except (OSError, ValueError):
            continue

        if other.get("finished") and all(other.get(key) == run[key] for key in ("version", "judge", "question_set")):
            return other

    return None


def change(key: str, now: float | None, before: float | None) -> float | None:
    """How much better (above 0) or worse, as a part of the old score. Noise is turned round first: near zero, a
    percentage of itself would make nothing look like a lot."""

    if now is None or before is None or _good(key, before) == 0:
        return None

    return (_good(key, now) - _good(key, before)) / _good(key, before)


def _moved(part: float) -> str:
    return "same" if abs(part) < 0.005 else f"{part:+.0%}"


def _line(key: str, score: float, moved: float | None) -> str:
    filled = round(score * 10)
    text = f"{SHORT.get(key, NAMES[key]):<17} {score:.2f} {'█' * filled}{'·' * (10 - filled)}"

    return text if moved is None else f"{text} {_moved(moved)}"


def _weak(one: dict) -> list[str]:
    return [key for key in runs_io.MEASURES if one["scores"].get(key) is not None and _good(key, one["scores"][key]) < WEAK]


def _worst_first(one: dict) -> tuple:
    """A wrong or made-up answer comes before a search that only put its passages in a bad order."""

    said = [one["scores"][key] for key in ("answer_accuracy", "says_not_found", "faithfulness") if one["scores"].get(key) is not None]

    return min(said, default=1.0), -len(_weak(one))


def _plain(text: str) -> str:
    """Text inside a Discord message: its signs for bold, links, mentions and code are shown as they are."""

    return re.sub(r"([\\`*_~|<>\[\]()#@])", r"\\\1", " ".join(text.split()))


def summary(run: dict, before: dict | None) -> dict:
    """The message itself, short enough to read on a phone."""

    now, old = means(run), means(before) if before else {}
    moved = {key: change(key, now[key], old.get(key)) for key in now}
    scored = [key for key in runs_io.MEASURES if now[key] is not None]
    worse = [key for key in scored if moved[key] is not None and moved[key] < -MUCH_WORSE]
    low = [key for key in scored if _good(key, now[key]) < WEAK]
    weak = sorted((one for one in run["questions"] if _weak(one)), key=_worst_first)

    if worse:
        colour, verdict = RED, f"🔴 **More than 20% worse than the run before:** {', '.join(NAMES[key] for key in worse)}"
    elif low:
        colour, verdict = AMBER, f"🟡 **Low average:** {', '.join(NAMES[key] for key in low)}"
    else:
        colour, verdict = GREEN, "🟢 **No average is low**" + (", and none fell by more than 20%" if before else "")

    def block(keys):
        return "```\n" + "\n".join(_line(key, now[key], moved[key]) for key in keys) + "\n```"

    higher, lower = [key for key in scored if not key.startswith("noise")], [key for key in scored if key.startswith("noise")]
    text = [verdict, f"{len(run['questions']) - len(weak)} of {len(run['questions'])} answers have no weak score."]

    if not run["finished"]:
        text.append("⚠️ This run is not finished: some answers or scores are missing.")
    if higher:
        text.append("**Higher is better**\n" + block(higher))
    if lower:
        text.append("**Lower is better**\n" + block(lower))

    text.append(f"Percentages: better (+) or worse (-) than the run of {before['started'][:10]}." if before
                else "No earlier run with the same questions and judge to compare with.")
    fields = []
    request = pull_request()

    if request:
        fields.append({"name": "Pull request into main", "value": request})

    if weak:
        shown = [f"**{number}.** {textwrap.shorten(_plain(one['question']), 110, placeholder=' …')}\n{', '.join(f'{SHORT.get(key, NAMES[key])} {one['scores'][key]:.2f}' for key in _weak(one)[:3])}"
                 for number, one in enumerate(weak[:5], start=1)]
        more = f"\n…and {len(weak) - 5} more in the file below" if len(weak) > 5 else ""
        fields.append({"name": "Answers to read first", "value": "\n".join(shown) + more})

    fields.append({"name": "More", "value": "Below: all scores and answers, and the corpus. Press **Expand** on a file to read it."})
    footer = f"Judge: {run['judge'] or 'none'} | Run {run['id']}"

    return {
        "title": "InfoMate answer quality (Ragas)", "color": colour, "timestamp": run["started"],
        "description": ("*" + _plain(textwrap.shorten(run["note"], 200, placeholder=" …")) + "*\n" if run["note"].strip() else "") + "\n".join(text),
        "fields": fields, "footer": {"text": footer[:2048]},
    }


def _head(text: str) -> str:
    return f"{'=' * WIDTH}\n{text}\n{'=' * WIDTH}"


def _wrapped(label: str, text: str) -> str:
    lines = [part for line in text.strip().splitlines() for part in (textwrap.wrap(line, WIDTH - 4, break_long_words=False) or [""])]

    return f"{label}\n" + "\n".join("    " + line if line else "" for line in lines)


def answers_text(run: dict, before: dict | None) -> str:
    """The first file: averages, a table of all scores, and every question. The scores come first, since a preview may
    end before the end of a long file."""

    now, old = means(run), means(before) if before else {}
    keys = [key for key in runs_io.MEASURES if now[key] is not None]
    parts = [_head(f"INFOMATE ANSWER QUALITY (RAGAS)   run {run['id']}"),
             f"Questions: {len(run['questions'])}\nJudge:     {run['judge'] or 'none'}\nNote:      {run['note'] or '-'}\nCompared:  {'run ' + before['id'] if before else 'no earlier run'}",
             _head("1. AVERAGES (0 to 1)")]
    rows = []

    for key in keys:
        moved = change(key, now[key], old.get(key))
        rows.append(f"{NAMES[key]:<26} {now[key]:.2f}  {'' if moved is None else _moved(moved):<6} {MEANING[key]}")

    parts += ["\n".join(rows), _head("2. SCORES OF EVERY QUESTION")]
    letters = {key: chr(ord("A") + at) for at, key in enumerate(keys)}
    parts.append("\n".join(f"{letters[key]} = {NAMES[key]}" for key in keys) + "\n* = weak")
    table = [f"{'question':<26}" + "".join(f"{letters[key]:>6} " for key in keys)]

    for one in run["questions"]:
        weak = _weak(one)
        table.append(f"{one['id'][:25]:<26}" + "".join(
            f"{'-':>6} " if one["scores"].get(key) is None else f"{one['scores'][key]:>6.2f}{'*' if key in weak else ' '}" for key in keys))

    parts += ["\n".join(line.rstrip() for line in table), _head("3. QUESTIONS AND ANSWERS")]

    for number, one in enumerate(run["questions"], start=1):
        scores = ", ".join(f"{NAMES[key]} {one['scores'][key]:.2f}" for key in keys if one["scores"].get(key) is not None)
        found = ", ".join(dict.fromkeys(part["document"] for part in one["contexts"]))
        parts.append("\n".join([
            f"--- {number}. {one['id']} ({one['kind']}) ---", _wrapped("Question:", one["question"]), _wrapped("Right answer:", one["reference"]),
            _wrapped("InfoMate's answer:", one["answer"]), _wrapped("Scores:", scores or "not scored"), _wrapped("Documents found:", found or "none"),
        ]))

    return "\n\n".join(parts) + "\n"


def corpus_text(run: dict, corpus: list[Path]) -> str:
    """The second file: the documents the questions were asked about."""

    # After a change of the corpus the files here are not the ones of that run
    if run["question_set"].partition("/")[0] != runs_io.question_set_id():
        return "The documents have changed since this run, so they are left out.\n"

    parts = [f"THE CORPUS: {len(corpus)} INVENTED DOCUMENTS\n" + "\n".join(f"  {number}. {path.name}" for number, path in enumerate(corpus, start=1))]
    parts += [_head(path.name) + "\n\n" + path.read_text(encoding="utf-8").strip() for path in corpus]

    return "\n\n".join(parts) + "\n"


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


async def send(run: dict, url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Two messages: in one, Discord would show the files above the scores."""

    before = earlier(run)
    files = {f"answers-{run['id']}.txt": answers_text(run, before), f"corpus-{run['id']}.txt": corpus_text(run, runs_io.corpus())}

    async with httpx.AsyncClient(timeout=30, transport=transport) as client:
        await _post(client, url, {"embeds": [summary(run, before)]}, {})
        await _post(client, url, {"content": "**All scores and answers**, then **the corpus**. Press **Expand** to read a file here."}, files)


async def _post(client: httpx.AsyncClient, url: str, message: dict, files: dict[str, str]) -> None:
    body = {"username": "InfoMate quality", "allowed_mentions": {"parse": []}, **message}
    parts = {f"files[{at}]": (name, text.encode("utf-8"), "text/plain; charset=utf-8") for at, (name, text) in enumerate(files.items())}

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


async def send_when_wanted(run: dict) -> None:
    """After an evaluation, for a pull request into main and nothing else. A report that does not arrive never fails the evaluation: its scores are saved."""

    if not pull_request():
        return

    try:
        url = address()

        # A try with a few questions is not news
        if url and run["finished"] and run["judge"] and "/" not in run["question_set"]:
            await send(run, url)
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
        print("\n\n" + answers_text(run, before) + "\n\n" + corpus_text(run, runs_io.corpus()))
        return 0

    url = address()

    if not url:
        sys.exit("EVAL_DISCORD_WEBHOOK is empty in backend/evals/.env.")

    asyncio.run(send(run, url))
    print("Sent.")

    return 0


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", nargs="?", help="the run's name; the newest when left out")
    parser.add_argument("--show", action="store_true", help="print the report and send nothing")

    try:
        sys.exit(main(parser.parse_args()))
    except NotSent as problem:
        sys.exit(str(problem))
