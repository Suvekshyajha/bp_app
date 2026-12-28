"""The command with a stand-in app and judge."""

import argparse
import asyncio

import pytest

import app_client
import evaluate_rag
import runs_io

QUESTIONS = [{"id": name, "kind": "Simple", "set": "staff", "question": f"{name}?", "reference": "right", "sources": [{"document": "d", "text": "t"}]} for name in ("a", "b", "c")]


class App:
    def __init__(self, fail_at=None):
        self.asked, self.fail_at = [], fail_at

    async def ensure_documents(self, _files):
        return {name: "id of " + name for names in runs_io.SETS.values() for name in names}

    async def ask(self, question, documents):
        assert documents == ["id of " + name for name in runs_io.SETS["staff"]]
        if question == self.fail_at:
            raise app_client.AppError("stopped")
        self.asked.append(question)
        return app_client.Answer("an answer", [{"document": "d.md", "text": "t"}])


class Judge:
    model = "judge"

    def __init__(self, stop_at=None):
        self.scored, self.stop_at = [], stop_at

    async def score(self, question, _answer, _reference, contexts):
        assert contexts == ["[d.md]\nt"]  # the judge is told which document a passage is from
        if question == self.stop_at:
            raise evaluate_rag.Unavailable("daily limit")
        self.scored.append(question)
        return {**{key: 0.5 for key in runs_io.MEASURES if key not in ("found", "cited", "says_not_found")}, "faithfulness": None}

    async def says_not_found(self, question, _answer):
        self.scored.append(question)
        return {"says_not_found": 1.0}


@pytest.fixture(autouse=True)
def small_set(tmp_path, monkeypatch):
    monkeypatch.setattr(runs_io, "questions", lambda: QUESTIONS)
    monkeypatch.setattr(runs_io, "RUNS", tmp_path)


def run(app, judge, **changes):
    options = argparse.Namespace(**{"note": "", "limit": None, "only": None, "resume": False, "again": False, "delay": 0, **changes})
    return asyncio.run(evaluate_rag.evaluate(options, app, judge))


def test_all_questions_are_asked_scored_and_marked_finished():
    assert run(App(), Judge()) == 0
    saved = runs_io.latest()

    assert saved["finished"] and saved["total"] == 3 and saved["judge"] == "judge"
    assert [one["scores"]["faithfulness"] for one in saved["questions"]] == [None] * 3
    assert saved["questions"][0]["scores"]["context_recall"] == 0.5
    assert (saved["questions"][0]["scores"]["found"], saved["questions"][0]["scores"]["cited"]) == (1, 0)  # kept beside the judge's
    assert saved["questions"][0]["scores"]["says_not_found"] is None


def test_a_question_without_an_answer_is_only_checked_for_saying_so(monkeypatch):
    monkeypatch.setattr(runs_io, "questions", lambda: [{**QUESTIONS[0], "kind": runs_io.NO_ANSWER, "sources": []}])

    assert run(App(), Judge()) == 0
    scores = runs_io.latest()["questions"][0]["scores"]
    assert {key for key, score in scores.items() if score is not None} == {"says_not_found"}


def test_the_run_is_saved_after_every_question():
    assert run(App(fail_at="c?"), Judge()) == 1
    saved = runs_io.latest()

    assert [one["id"] for one in saved["questions"]] == ["a", "b"] and not saved["finished"]


def test_resume_skips_finished_questions():
    run(App(), Judge(stop_at="b?"))
    assert not runs_io.latest()["finished"]
    app, judge = App(), Judge()

    assert run(app, judge, resume=True) == 0
    assert app.asked == [] and judge.scored == ["b?", "c?"]
    assert runs_io.latest()["finished"]


def test_resume_refuses_another_question_set_and_another_judge(monkeypatch):
    run(App(), Judge(stop_at="b?"))
    other = Judge()
    other.model = "other"

    with pytest.raises(SystemExit, match="judge"):
        run(App(), other, resume=True)

    monkeypatch.setattr(runs_io, "question_set_id", lambda: "changed")
    with pytest.raises(SystemExit, match="changed"):
        run(App(), Judge(), resume=True)


def test_without_a_judge_the_answers_are_kept_and_can_be_scored_later():
    assert run(App(), None) == 0
    saved = runs_io.latest()
    assert saved["finished"] and saved["judge"] is None
    assert all(score is None for one in saved["questions"] for key, score in one["scores"].items() if key not in ("found", "cited"))
    assert saved["questions"][0]["scores"]["found"] == 1  # needs no judge

    app = App()
    assert run(app, Judge(), resume=True) == 0
    assert app.asked == [] and runs_io.latest()["judge"] == "judge"


def test_only_and_limit_make_a_short_run():
    run(App(), None, limit=2)
    assert [one["id"] for one in runs_io.latest()["questions"]] == ["a", "b"]

    runs_io.RUNS.joinpath(runs_io.latest()["id"] + ".json").unlink()
    run(App(), None, only="b")
    assert [one["id"] for one in runs_io.latest()["questions"]] == ["b"]

    with pytest.raises(SystemExit):
        run(App(), None, only="nothing")


@pytest.mark.parametrize("extra", [{"limit": 1}, {"only": "a"}, {"note": "x"}])
def test_resume_refuses_options_it_would_ignore(extra):
    run(App(), Judge(stop_at="b?"))

    with pytest.raises(SystemExit, match="--resume"):
        run(App(), Judge(), resume=True, **extra)


def test_the_password_is_not_sent_to_another_machine(monkeypatch):
    monkeypatch.setenv("EVAL_APP_URL", "https://infomate.example")
    monkeypatch.setenv("EVAL_EMAIL", "a@example.com")
    monkeypatch.setenv("EVAL_PASSWORD", "pw")
    monkeypatch.setattr(evaluate_rag, "AppClient", lambda *_: pytest.fail("contacted"))

    with pytest.raises(SystemExit, match="not this machine"):
        asyncio.run(evaluate_rag.main(argparse.Namespace(remote=False, no_judge=True)))


def answered(**changes):
    old = runs_io.new_run("", "other judge", 3)
    old.update(id="20260101-000000", finished=True, **changes)
    old["questions"] = [{**runs_io.row(one, "saved answer", [{"document": "d.md", "text": "t"}]), "scores": runs_io.clean({"faithfulness": 1.0}), "scored": True} for one in QUESTIONS]
    runs_io.save(old)
    return old


def test_again_scores_the_saved_answers_in_a_new_run_without_the_app():
    old, judge = answered(), Judge()

    assert run(None, judge, again=True) == 0  # no app at all: nothing is asked
    new = runs_io.latest()

    assert new["id"] != old["id"] and new["judge"] == "judge" and new["finished"] and old["id"] in new["note"]
    assert [one["answer"] for one in new["questions"]] == ["saved answer"] * 3 and judge.scored == ["a?", "b?", "c?"]
    assert new["questions"][0]["scores"]["faithfulness"] is None  # the other judge's score is not taken over
    assert runs_io.load(runs_io.RUNS / f"{old['id']}.json") == old


def test_again_can_be_resumed_after_a_limit():
    answered()

    assert run(None, Judge(stop_at="b?"), again=True) == 1
    judge = Judge()
    assert run(None, judge, resume=True) == 0
    assert judge.scored == ["b?", "c?"]


def test_again_needs_a_run_with_all_of_its_answers():
    with pytest.raises(SystemExit):
        run(None, Judge(), again=True)

    answered(total=4)

    with pytest.raises(SystemExit):
        run(None, Judge(), again=True)


@pytest.mark.parametrize("extra", [{"resume": True}, {"limit": 1}, {"only": "a"}])
def test_again_refuses_options_it_would_ignore(extra):
    answered()

    with pytest.raises(SystemExit):
        run(None, Judge(), again=True, **extra)


def test_the_login_happens_only_when_something_is_asked():
    logins = []

    async def login():
        logins.append(1)

    def go(app, **changes):
        options = argparse.Namespace(**{"note": "", "limit": None, "only": None, "resume": False, "again": False, "delay": 0, **changes})
        return asyncio.run(evaluate_rag.evaluate(options, app, Judge(), login))

    answered()
    assert go(None, again=True) == 0 and logins == []
    assert go(App()) == 0 and logins == [1]
