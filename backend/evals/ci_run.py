"""What GitHub runs for a pull request into main: measure, compare with main, report. Used by .github/workflows/ci.yml.

    python ci_run.py --baseline baseline.json --accepted accepted.json

A result worse than the limit is measured a second time and judged on the mean of both, so one unlucky run stops
nobody. Ends with 0 (fine), 1 (worse) or 2 (could not be measured). Started again after a stop it goes on where it was.
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import discord_report
import gate
import report_words
import runs_io

# Seconds between two questions. One takes about 4,000 tokens, and a small plan allows 8,000 a minute: at the limit
# the app leaves out its smaller steps (such as rewording the question), and the scores would be too low
DELAY = 25
CODES = {gate.FINE: 0, gate.NEW: 0, gate.WORSE: 1, gate.UNMEASURED: 2}


def measure(*flags: str) -> None:
    """Its exit code says nothing the run file does not say better."""

    subprocess.run([sys.executable, "evaluate_rag.py", "--delay", str(DELAY), *flags], check=False, cwd=runs_io.HERE)


def _runs() -> list[dict]:
    return [runs_io.load(path) for path in sorted(runs_io.RUNS.glob("*.json")) if runs_io.RUN_ID.fullmatch(path.stem)]


def _measured(wanted: int) -> list[dict]:
    """The runs of this folder, after asking for what is missing to have `wanted` finished ones."""

    runs = _runs()

    if runs and not runs[-1]["finished"]:
        measure("--resume")
    elif len(runs) < wanted:
        measure("--note", "second measurement" if runs else "pull request")

    return _runs()


def decide(before: dict | None) -> tuple[dict | None, gate.Verdict]:
    runs = _measured(1)

    if not runs or not runs[-1]["finished"]:
        return None, gate.Verdict(gate.UNMEASURED, why="the evaluation stopped before its end")

    verdict = gate.compare(gate.mean_run(runs), before)

    if verdict.state == gate.WORSE and len(runs) == 1:
        print("\nWorse than main: measuring a second time, to judge on the mean of both.\n", flush=True)
        runs = _measured(2)

        if len(runs) < 2 or not runs[-1]["finished"]:
            return None, gate.Verdict(gate.UNMEASURED, why="the second measurement stopped before its end")

        verdict = gate.compare(gate.mean_run(runs), before)

    return gate.mean_run(runs), verdict


def table(run: dict | None, before: dict | None, verdict: gate.Verdict) -> str:
    """For the page of the workflow run (Markdown)."""

    head, sentence = report_words.verdict_text(verdict)
    text = [f"## Answer quality (Ragas)\n\n**{head}.** {sentence}"]

    if run:
        now, old = gate.means(run), gate.means(before) if gate.comparable(run, before) else {}
        text.append("\n| Measure | main | this version | change |\n|---|---|---|---|")

        for key in runs_io.MEASURES:
            moved = gate.change(key, now[key], old.get(key))
            cells = ["-" if score is None else f"{score:.2f}" for score in (old.get(key), now[key])]
            mark = " **worse**" if verdict.state == gate.WORSE and key in verdict.measures else ""
            text.append(f"| {report_words.NAMES[key]} | {cells[0]} | {cells[1]} | {'-' if moved is None else report_words.moved_text(moved)}{mark} |")

        text.append("\nNoise: lower is better, and the change says better (+) or worse (-).")

    if verdict.state == gate.UNMEASURED:
        text.append('\nThis does not mean that the answers are worse. When the limit of the day is free again, choose "Re-run failed jobs": it goes on where it stopped.')

    return "\n".join(text) + "\n"


def main(options) -> int:
    before = json.loads(options.baseline.read_text(encoding="utf-8")) if options.baseline.is_file() else None
    run, verdict = decide(before)
    text = table(run, before, verdict)
    print("\n" + text)

    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as page:
            page.write(text)

    if run:
        options.accepted.write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
        asyncio.run(discord_report.send_when_wanted(run, before, verdict))

    return CODES[verdict.state]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", type=Path, required=True, help="the scores of main (may be missing)")
    parser.add_argument("--accepted", type=Path, required=True, help="where to write this version's scores")
    sys.exit(main(parser.parse_args()))
