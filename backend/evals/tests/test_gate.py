"""The gate and the run on GitHub: when a pull request is stopped, and when it is not."""

import json
from argparse import Namespace

import pytest

import ci_run
import discord_report
import gate
import runs_io


def make(run_id="20261229-100000", guesses=0, finished=True, missing=0, **scores):
    """10 questions with an answer and 4 without."""

    questions = []

    for at in range(14):
        silent = at >= 10
        values = dict.fromkeys(runs_io.MEASURES)

        if silent:
            values["says_not_found"] = 0.0 if at - 10 < guesses else 1.0
        else:
            values |= {key: 0.05 if key.startswith("noise") else 0.8 for key in runs_io.MEASURES if key != "says_not_found"} | scores
            if at < missing:
                values["faithfulness"] = None

        questions.append({"id": f"q{at}", "kind": runs_io.NO_ANSWER if silent else "Simple", "question": "Q?", "reference": "R", "sources": [],
                          "answer": "A", "contexts": [], "scores": values, "scored": True})

    return {"version": runs_io.VERSION, "id": run_id, "started": "2026-12-29T10:00:00Z", "finished": finished, "note": "", "judge": "judge",
            "question_set": runs_io.question_set_id(), "total": 14, "questions": questions}


@pytest.mark.parametrize("now, state", [(0.8, gate.FINE), (0.64, gate.FINE), (0.639, gate.WORSE), (0.95, gate.FINE)])
def test_twenty_percent_passes_and_a_little_more_does_not(now, state):
    assert gate.compare(make(faithfulness=now), make()).state == state


def test_the_worse_measures_are_named():
    assert gate.compare(make(cited=0.1, found=0.1), make()).measures == ["found", "cited"]


def test_double_a_little_noise_is_fine_and_a_lot_is_not():
    assert gate.compare(make(noise_relevant=0.10), make()).state == gate.FINE
    assert gate.compare(make(noise_relevant=0.30), make()).measures == ["noise_relevant"]


@pytest.mark.parametrize("before, now, state", [(0, 1, gate.FINE), (0, 2, gate.WORSE), (1, 2, gate.FINE), (3, 0, gate.FINE)])
def test_one_more_guess_is_chance_and_two_are_not(before, now, state):
    assert gate.compare(make(guesses=now), make(guesses=before)).state == state


def test_an_old_score_of_zero_cannot_get_worse():
    assert gate.compare(make(cited=0.0), make(cited=0.0)).state == gate.FINE


def test_missing_scores_are_not_called_worse():
    assert gate.compare(make(missing=2), make()).state == gate.FINE  # 8 of 10
    found = gate.compare(make(missing=3), make())
    assert (found.state, found.measures) == (gate.UNMEASURED, ["faithfulness"])
    assert gate.compare(make(finished=False), make()).state == gate.UNMEASURED


@pytest.mark.parametrize("before", [None, {**make(), "judge": "another"}, {**make(), "question_set": "another"}, make(finished=False)])
def test_what_cannot_be_compared_is_said_and_not_guessed(before):
    assert gate.compare(make(faithfulness=0.1), before).state == gate.NEW


def test_two_runs_are_judged_on_their_mean():
    merged = gate.mean_run([make(faithfulness=0.5), make("20261229-110000", faithfulness=0.9)])
    assert merged["id"] == "20261229-110000"
    assert gate.means(merged)["faithfulness"] == pytest.approx(0.7)
    assert gate.means(merged)["says_not_found"] == 1.0


@pytest.fixture
def github(tmp_path, monkeypatch):
    """ci_run with a stand-in for the evaluation: each call of measure() takes the next of `todo`."""

    asked, sent, todo = [], [], []
    monkeypatch.setattr(runs_io, "RUNS", tmp_path / "runs")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "page.md"))
    runs_io.RUNS.mkdir()

    def measure(*flags):
        asked.append(flags)
        if todo:
            runs_io.save(todo.pop(0))

    async def report(run, before, verdict):
        sent.append(verdict.state)

    monkeypatch.setattr(ci_run, "measure", measure)
    monkeypatch.setattr(discord_report, "send_when_wanted", report)

    def start(*runs, before=make()):
        todo.extend(runs)
        path = tmp_path / "baseline.json"
        path.unlink(missing_ok=True)
        if before:
            path.write_text(json.dumps(before), encoding="utf-8")
        return ci_run.main(Namespace(baseline=path, accepted=tmp_path / "accepted.json"))

    return Namespace(start=start, asked=asked, sent=sent, page=tmp_path / "page.md", accepted=tmp_path / "accepted.json")


def test_a_good_version_is_measured_once_and_reported(github):
    assert github.start(make()) == 0
    assert len(github.asked) == 1 and github.sent == [gate.FINE]
    assert "**Passed.** No score fell" in github.page.read_text(encoding="utf-8")
    assert json.loads(github.accepted.read_text(encoding="utf-8"))["finished"]


def test_one_unlucky_run_stops_nobody(github):
    assert github.start(make(faithfulness=0.6), make("20261229-110000", faithfulness=0.8)) == 0
    assert len(github.asked) == 2 and github.sent == [gate.FINE]


def test_twice_worse_is_stopped_with_one_report(github):
    assert github.start(make(faithfulness=0.5), make("20261229-110000", faithfulness=0.5)) == 1
    assert github.sent == [gate.WORSE]
    assert "| Faithfulness | 0.80 | 0.50 | -38% **worse** |" in github.page.read_text(encoding="utf-8")


@pytest.mark.parametrize("runs", [(), (make(finished=False),), (make(faithfulness=0.1), make("20261229-110000", finished=False))])
def test_a_limit_that_is_used_up_is_not_called_worse(github, runs):
    assert github.start(*runs) == 2
    assert github.sent == [] and not github.accepted.exists()
    assert "Could not be measured" in github.page.read_text(encoding="utf-8")


def test_started_again_it_goes_on_where_it_stopped(github):
    runs_io.save(make(finished=False))
    assert github.start(make()) == 0
    assert github.asked == [("--resume",)]


def test_the_first_run_of_all_is_accepted(github):
    assert github.start(make(faithfulness=0.3), before=None) == 0
    assert github.sent == [gate.NEW]
