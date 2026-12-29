"""The Discord report, with a stand-in for Discord."""

import ast
import asyncio
import json
from pathlib import Path

import httpx
import pytest

import discord_report as report
import gate
import runs_io

FINE = gate.Verdict(gate.FINE)
URL = "https://discord.com/api/webhooks/123/secret-Token_1"


def make(run_id="20261229-100000", score=0.9, count=3, **changes):
    scores = {key: (0.05 if key.startswith("noise") else score) for key in runs_io.MEASURES}
    one = {"kind": "Simple", "question": "How long is the *warranty*?", "reference": "3 years", "sources": [], "answer": "3 years [C1]",
           "contexts": [{"document": "lamp.md", "text": "t"}], "scored": True}

    return {"version": runs_io.VERSION, "id": run_id, "started": "2026-12-29T10:00:00Z", "finished": True, "note": "", "judge": "judge",
            "question_set": runs_io.question_set_id(), "total": count, "questions": [{**one, "id": f"q{at}", "scores": dict(scores)} for at in range(count)], **changes}


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(runs_io, "RUNS", tmp_path)
    for name in ("EVAL_DISCORD_WEBHOOK", "GITHUB_EVENT_NAME", "GITHUB_BASE_REF", "GITHUB_REF", "GITHUB_REPOSITORY"):  # these tests run on GitHub too
        monkeypatch.delenv(name, raising=False)


def on_github(monkeypatch, event="pull_request", base="main", ref="refs/pull/12/merge"):
    for name, value in {"EVENT_NAME": event, "BASE_REF": base, "REF": ref, "REPOSITORY": "someone/app"}.items():
        monkeypatch.setenv("GITHUB_" + name, value)


def post(run, *answers):
    asked, left = [], list(answers)

    def discord(request):
        asked.append(request)
        found = left.pop(0)
        if isinstance(found, Exception):
            raise found
        return found

    asyncio.run(report.send(run, URL, transport=httpx.MockTransport(discord)))
    return asked


def test_the_names_are_those_of_the_quality_page():
    source = (Path(runs_io.HERE).parent / "orchestrator" / "quality_report.py").read_text(encoding="utf-8")
    names = next(ast.literal_eval(node.value) for node in ast.parse(source).body if isinstance(node, ast.Assign) and node.targets[0].id == "NAMES")
    assert report.NAMES == {key: name for key, (name, _) in names.items()}
    assert set(report.NAMES) == set(report.MEANING) == set(runs_io.MEASURES)


OK = httpx.Response(200, json={})


def test_the_scores_come_first_then_the_answers_and_the_corpus():
    first, second = post(make(), OK, OK)
    assert json.loads(first.content)["embeds"][0]["title"] == "InfoMate answer quality (Ragas)"
    body = second.content.decode("utf-8")
    assert body.index('name="files[0]"; filename="answers-20261229-100000.txt"') < body.index('name="files[1]"; filename="corpus-20261229-100000.txt"')
    for request in (first, second):
        assert request.url.params["wait"] == "true"
        assert '"allowed_mentions":{"parse":[]}' in request.content.decode("utf-8").replace(" ", "")
        assert "secret-Token_1" not in request.content.decode("utf-8")


def test_the_files_hold_the_scores_the_answers_and_every_document():
    answers = report.answers_text(make(), None)
    assert answers.index("1. AVERAGES") < answers.index("2. SCORES") < answers.index("3. QUESTIONS")
    text = report.corpus_text(make(), runs_io.corpus())
    for path in runs_io.corpus():
        assert path.read_text(encoding="utf-8").strip() in text


def test_other_documents_than_the_run_was_asked_about_are_left_out():
    assert "changed since this run" in report.corpus_text(make(question_set="other"), runs_io.corpus())


def test_the_colour_follows_the_scores():
    assert report.summary(make(), None)["color"] == report.GREEN
    assert report.summary(make(score=0.4), None)["color"] == report.AMBER
    assert report.summary(make(score=0.7), make(score=0.9))["color"] == report.RED
    assert report.summary(make(score=0.73), make(score=0.9))["color"] == report.GREEN  # 19% lower


def test_a_little_noise_is_not_a_big_change():
    assert gate.change("noise_relevant", 0.09, 0.07) == pytest.approx(-0.0215, abs=0.001)
    assert gate.change("faithfulness", 0.5, 0.0) is None
    assert gate.change("faithfulness", None, 0.5) is None


def test_a_made_up_answer_is_named_before_a_badly_ordered_search():
    run = make()
    run["questions"][0]["scores"].update(context_precision=0.0, cited=0.0)
    run["questions"][2].update(question="Made up?", scores={**dict.fromkeys(runs_io.MEASURES), "says_not_found": 0.0})
    assert report.summary(run, None)["fields"][0]["value"].startswith("**1.** Made up?")


def test_a_long_run_stays_inside_discords_limits():
    run = make(score=0.1, count=60, note="n" * 5000, judge="j" * 100)
    for one in run["questions"]:
        one["question"] = "*[long]* " * 200
    found = report.summary(run, make(score=0.9))
    texts = [found["title"], found["description"], found["footer"]["text"], *(part for one in found["fields"] for part in one.values())]
    assert len(found["description"]) <= 4096 and sum(map(len, texts)) <= 6000
    assert all(len(one["value"]) <= 1024 for one in found["fields"])


def test_the_lines_of_the_table_fit_a_phone():
    lines = [line for part in report.summary(make(), make(score=0.95))["description"].split("```")[1::2] for line in part.strip().splitlines()]
    assert len(lines) == len(runs_io.MEASURES) and max(map(len, lines)) <= 40


def test_it_is_compared_only_with_an_earlier_run_of_the_same_kind():
    for run in (make("20261229-080000"), make("20261229-090000", judge="another"), make("20261229-091000", finished=False), make("20261229-110000")):
        runs_io.save(run)
    (runs_io.RUNS / "20261229-095000.json").write_text("broken", encoding="utf-8")
    assert report.earlier(make())["id"] == "20261229-080000"


def test_a_limit_is_waited_out(monkeypatch):
    waited = []

    async def sleep(seconds):
        waited.append(seconds)

    monkeypatch.setattr(report.asyncio, "sleep", sleep)
    assert len(post(make(), httpx.Response(429, json={"retry_after": 1.5}), OK, OK)) == 3
    assert waited == [1.5]


@pytest.mark.parametrize("answer", [httpx.Response(404), httpx.Response(400), httpx.Response(302, headers={"location": "https://example.com"}), httpx.ConnectError(f"no way to {URL}")])
def test_an_error_never_names_the_address(answer):
    with pytest.raises(report.NotSent) as problem:
        post(make(), answer)
    assert "secret" not in str(problem.value)


@pytest.mark.parametrize("url", ["http://discord.com/api/webhooks/1/a", "https://discord.com.example.com/api/webhooks/1/a", "https://example.com/api/webhooks/1/a", "https://discord.com/api/webhooks/1/a?x=1"])
def test_only_a_discord_webhook_is_written_to(url, monkeypatch):
    monkeypatch.setenv("EVAL_DISCORD_WEBHOOK", url)
    with pytest.raises(report.NotSent) as problem:
        report.address()
    assert url not in str(problem.value)


def test_after_an_evaluation_only_a_whole_finished_run_is_sent(monkeypatch, capsys):
    sent = []

    async def send(run, _url, *_):
        sent.append(run["id"])
        raise report.NotSent("Discord refused the report (HTTP 400).")

    monkeypatch.setattr(report, "send", send)
    on_github(monkeypatch)
    asyncio.run(report.send_when_wanted(make(), None, FINE))  # no address: nothing happens
    monkeypatch.setenv("EVAL_DISCORD_WEBHOOK", URL)
    for changes in ({"finished": False}, {"judge": None}, {"question_set": "abc/q1"}):
        asyncio.run(report.send_when_wanted(make(**changes), None, FINE))
    assert sent == []

    asyncio.run(report.send_when_wanted(make(), None, FINE))  # a report that does not arrive raises nothing
    assert sent == ["20261229-100000"]
    assert "python discord_report.py 20261229-100000" in capsys.readouterr().out


@pytest.mark.parametrize("where", [None, {"event": "push", "base": "", "ref": "refs/heads/main"}, {"base": "modifications"}, {"event": "workflow_dispatch"}])
def test_nothing_is_sent_by_itself_but_for_a_pull_request_into_main(where, monkeypatch):
    sent = []

    async def send(run, _url, *_):
        sent.append(run["id"])

    monkeypatch.setattr(report, "send", send)
    monkeypatch.setenv("EVAL_DISCORD_WEBHOOK", URL)
    if where:
        on_github(monkeypatch, **where)
    asyncio.run(report.send_when_wanted(make(), None, FINE))
    assert sent == []

    on_github(monkeypatch)
    asyncio.run(report.send_when_wanted(make(), None, FINE))
    assert sent == ["20261229-100000"]
    assert report.summary(make(), None)["fields"][0]["value"] == "https://github.com/someone/app/pull/12"


def test_a_change_too_small_to_show_is_called_the_same():
    assert [report.moved_text(part) for part in (0.0, -0.004, 0.03, -0.25)] == ["same", "same", "+3%", "-25%"]
