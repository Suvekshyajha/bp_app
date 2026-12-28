"""The saved quality runs and judging them by hand: who may, what is read from the files, and what stays hidden."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

import quality_runs
import rate_limit
from quality_reviews import agreement
from tests.test_admin import (  # noqa: F401 (fixtures)
    ADMIN, ORIGIN, OTHER_ADMIN, USER, api, clean_limiters, db, login, make, plain_cookies,
)

RUN = "20261228-100000"
REVIEW = {"correct": "yes", "grounded": "partly", "relevant": "yes", "found": "no"}
SCORES = {
    "faithfulness": 0.9, "answer_relevancy": 0.8, "context_precision": 1.0,
    "context_recall": 0.1, "noise_relevant": 0.2, "noise_irrelevant": None,
}


NEW = {"answer_accuracy": 0.75, "found": 1.0, "cited": 0.5, "says_not_found": None}
ALL = {**SCORES, **dict.fromkeys(NEW)}  # what a run of version 1 becomes


def question(name, **scores):
    return {
        "id": name, "question": f"{name}?", "answer": f"SECRET answer {name}", "reference": "right",
        "contexts": [{"document": "leave.md", "text": "SECRET passage"}], "scores": {**SCORES, **scores},
    }


def run(**changes):
    return {
        "version": 1, "started": "2026-12-28T10:00:00Z", "finished": True, "note": "", "judge": "judge-a",
        "question_set": "abc", "total": 4, "questions": [question("one"), question("two", faithfulness=None), question("three"), question("four")], **changes,
    }


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("QUALITY_RUNS_DIR", str(tmp_path))
    rate_limit.quality_limiter._events.clear()
    return tmp_path


def put(folder, name=RUN, content=None):
    (folder / f"{name}.json").write_text(content if isinstance(content, str) else json.dumps(content or run()), encoding="utf-8")


def judge(api, body=REVIEW, run_id=RUN, name="one"):  # noqa: F811
    return api.put(f"/api/admin/quality/{run_id}/questions/{name}/review", json=body, headers={"Origin": ORIGIN})


# ---------- Who ----------

def test_only_an_administrator_reads_or_judges(api, db, folder):  # noqa: F811
    put(folder)
    make(db, USER)

    for expected in (401, 404):
        assert api.get("/api/admin/quality").status_code == expected
        assert api.get(f"/api/admin/quality/{RUN}").status_code == expected
        assert judge(api).status_code == expected
        login(api, USER)


@pytest.fixture
def boss(api, db):  # noqa: F811
    make(db, ADMIN)
    login(api, ADMIN)
    return api


# ---------- The files ----------

def test_newest_first_and_at_most_twenty(boss, folder):
    for day in range(1, 26):
        put(folder, f"202612{day:02}-100000")

    ids = [one["id"] for one in boss.get("/api/admin/quality").json()["runs"]]

    assert len(ids) == 20 and ids[0] == "20261225-100000" and ids == sorted(ids, reverse=True)


@pytest.mark.parametrize("content", [
    "{half", "[]", "null", run(version=3), run(version=True), run(version=2), run(version=[]), run(questions=[question("a", faithfulness=7)]), run(questions=[question("a", faithfulness="high")]),
    run(questions=[question("a", faithfulness=True)]), run(questions=[question("a"), question("a")]), run(questions="x"), run(started="soon"),
    run(note=5), run(total="many"), "[" * 100_000, run(note="x" * 3_000_000),
    json.dumps(run(note="N")).replace('"N"', r'"\ud800"'),
])
def test_a_broken_or_foreign_file_is_skipped(boss, folder, content):
    put(folder)
    put(folder, "20261229-100000", content)
    put(folder, "notes")

    assert [one["id"] for one in boss.get("/api/admin/quality").json()["runs"]] == [RUN]
    assert boss.get("/api/admin/quality/20261229-100000").status_code == 404


def test_no_folder_is_an_empty_list(boss, monkeypatch, tmp_path):
    monkeypatch.setenv("QUALITY_RUNS_DIR", str(tmp_path / "missing"))

    assert boss.get("/api/admin/quality").json() == {"runs": []}


def test_the_list_holds_means_and_no_answers(boss, folder):
    put(folder)
    reply = boss.get("/api/admin/quality")
    found = reply.json()["runs"][0]

    assert "SECRET" not in reply.text and "questions" not in found
    assert found["means"]["faithfulness"] == {"mean": 0.9, "scored": 3}
    assert found["means"]["noise_irrelevant"] == {"mean": None, "scored": 0}
    assert (found["done"], found["total"], found["reviewed"]) == (4, 4, 0)
    assert reply.headers["cache-control"] == "no-store"


# ---------- Judging ----------

def test_scores_are_hidden_until_judged(boss, folder):
    put(folder)
    before = boss.get(f"/api/admin/quality/{RUN}").json()["questions"]

    assert [(one["scores"], one["review"]) for one in before] == [(None, None)] * 4
    assert before[0]["answer"] == "SECRET answer one" and before[0]["contexts"][0]["text"] == "SECRET passage"

    saved = judge(boss)

    assert saved.status_code == 200 and saved.json()["scores"] == ALL and saved.json()["review"] == REVIEW
    after = boss.get(f"/api/admin/quality/{RUN}").json()["questions"]
    assert after[0]["scores"] == ALL and after[1]["scores"] is None


def test_judging_again_replaces_the_first(boss, folder):
    put(folder)
    judge(boss)
    judge(boss, {**REVIEW, "correct": "no"})
    found = boss.get("/api/admin/quality").json()["runs"][0]

    assert found["reviewed"] == 1
    assert found["reviews"]["correct"] == {"yes": 0, "partly": 0, "no": 1}


def test_two_administrators_keep_their_own(boss, db, folder):  # noqa: F811
    put(folder)
    judge(boss)
    make(db, OTHER_ADMIN)
    login(boss, OTHER_ADMIN)

    assert boss.get(f"/api/admin/quality/{RUN}").json()["questions"][0]["scores"] is None
    judge(boss, {**REVIEW, "correct": "no"})
    found = boss.get("/api/admin/quality").json()["runs"][0]

    assert found["reviewed"] == 1
    assert found["reviews"]["correct"] == {"yes": 0, "partly": 0, "no": 1}  # another's opinion would influence this one


@pytest.mark.parametrize("run_id, name, body, status", [
    ("20260101-000000", "one", REVIEW, 404), (RUN, "nine", REVIEW, 404), ("..%2F..%2F.env", "one", REVIEW, 404), ("notes", "one", REVIEW, 404),
    (RUN, "one", {**REVIEW, "correct": "maybe"}, 422), (RUN, "one", {"correct": "yes"}, 422),
])
def test_an_unknown_run_question_or_answer_is_refused(boss, folder, run_id, name, body, status):
    put(folder)
    put(folder, "notes")

    assert judge(boss, body, run_id, name).status_code == status


def test_a_run_file_that_is_gone_or_shorter_does_not_break_the_page(boss, folder):
    put(folder)
    judge(boss)
    put(folder, content=run(questions=[question("two")]))
    found = boss.get("/api/admin/quality").json()["runs"][0]
    assert found["reviewed"] == 0 and found["reviews"]["correct"]["yes"] == 0

    (folder / f"{RUN}.json").unlink()
    assert boss.get("/api/admin/quality").json() == {"runs": []}


def test_agreement_counts_only_answers_with_both(boss, folder):
    assert agreement([("yes", 0.9), ("yes", 0.5), ("partly", 0.5), ("no", 0.2), ("no", None)]) == {"compared": 4, "agree": 3}

    put(folder)
    judge(boss)
    judge(boss, name="two")
    found = boss.get("/api/admin/quality").json()["runs"][0]["agreement"]

    # one: partly against 0.9; two has no faithfulness score
    assert found == {
        "correct": {"compared": 0, "agree": 0},  # a run of version 1 has no answer accuracy
        "grounded": {"compared": 1, "agree": 0}, "relevant": {"compared": 2, "agree": 2}, "found": {"compared": 2, "agree": 2},
    }


def test_too_many_requests_are_refused(boss, monkeypatch):
    monkeypatch.setattr(rate_limit.quality_limiter, "max_events", 1)

    assert boss.get("/api/admin/quality").status_code == 200
    assert boss.get("/api/admin/quality").status_code == 429


def test_the_page_reads_the_folder_the_command_writes_to(monkeypatch):
    monkeypatch.delenv("QUALITY_RUNS_DIR")

    assert quality_runs.folder().parts[-3:] == ("backend", "evals", "runs")


def test_the_averages_of_a_very_small_run_are_hidden_until_it_is_judged(boss, folder):
    """The average of one answer is that answer's score."""

    put(folder, content=run(questions=[question("one"), question("two")]))
    found = boss.get("/api/admin/quality").json()["runs"][0]
    assert found["hidden"] and all(one["mean"] is None for one in found["means"].values())
    assert boss.get(f"/api/admin/quality/{RUN}").json()["hidden"]

    judge(boss)
    judge(boss, name="two")
    found = boss.get("/api/admin/quality").json()["runs"][0]
    assert not found["hidden"] and found["means"]["faithfulness"]["mean"] == 0.9

    put(folder)
    assert not boss.get("/api/admin/quality").json()["runs"][0]["hidden"]


def test_the_command_finds_the_passages_in_what_the_chat_really_sends():
    """backend/evals reads the "done" message of the chat: built here by the code that sends it."""

    import chat_pb2
    from tests.test_chat_client_documents import real

    source = Path(__file__).resolve().parents[2] / "evals" / "app_client.py"
    spec = importlib.util.spec_from_file_location("evals_app_client", source)
    client = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = client  # its dataclass looks itself up
    spec.loader.exec_module(client)

    sent = [real._result_for_frontend(chat_pb2.RetrievedMessage(id="1", content="25 days", **more))
            for more in ({"document_id": "d1", "filename": "leave.md"}, {})]

    assert client.passages(sent) == [{"document": "leave.md", "text": "25 days"}]


# ---------- The report ----------

def report(api, ending=""):  # noqa: F811
    return api.get(f"/api/admin/quality/{RUN}/report{ending}")


def pdf_text(reply):
    from io import BytesIO

    from pypdf import PdfReader

    return " ".join(" ".join(page.extract_text() for page in PdfReader(BytesIO(reply.content)).pages).split())


def test_only_an_administrator_gets_the_report(api, db, folder):  # noqa: F811
    put(folder)
    make(db, USER)

    for expected in (401, 404):
        assert report(api).status_code == report(api, ".pdf").status_code == expected
        login(api, USER)


def test_the_report_has_every_score_and_the_page_stays_blind(boss, folder):
    put(folder)
    judge(boss)
    found = report(boss).json()

    assert [one["scores"]["context_recall"] for one in found["questions"]] == [0.1] * 4
    assert found["questions"][0]["review"] == REVIEW and found["questions"][1]["review"] is None
    assert found["questions"][0]["weak"] == ["context_recall"]
    assert found["documents"] == ["leave.md"]
    assert "Furthest from it: Context recall (0.10)." in found["findings"]
    assert any("judged 1 of 4 answers by hand: 1 correct" in one for one in found["findings"])
    assert boss.get(f"/api/admin/quality/{RUN}").json()["questions"][1]["scores"] is None


def test_the_pdf_shows_questions_answers_scores_and_passages(boss, folder):
    put(folder)
    reply = report(boss, ".pdf")
    text = pdf_text(reply)

    assert reply.headers["content-type"] == "application/pdf" and "attachment" in reply.headers["content-disposition"]
    assert reply.headers["cache-control"] == "private, no-store" and reply.content.startswith(b"%PDF")
    for expected in ("Answer quality report", "judge-a", "Context recall", "one?", "right", "SECRET answer one", "SECRET passage", "Not judged by hand yet"):
        assert expected in text


def test_text_in_a_run_is_never_read_as_a_tag(boss, folder):
    """ReportLab's own tags can open files and addresses."""

    bad = '<img src="file:///C:/secret.png"/> <a href="http://x">y</a> <b>open & 25\u202fdays\u2011off \u4e2d'
    put(folder, content=run(note=bad, judge=bad, questions=[{**question("one"), "question": bad, "answer": f"**x{bad}**\n* {bad}\n# {bad}", "reference": bad, "contexts": [{"document": bad, "text": bad}]}]))
    reply = report(boss, ".pdf")

    assert reply.status_code == 200
    assert '<img src="file:///C:/secret.png"/>' in pdf_text(reply) and "25 days-off ?" in pdf_text(reply)


@pytest.mark.parametrize("changes", [
    {"judge": None, "questions": [question("one", **dict.fromkeys(SCORES))]},
    {"questions": [], "finished": False},
    {"questions": [{**question("one"), "answer": "", "contexts": []}]},
    {"questions": [{**question("one"), "answer": "word " * 9000, "contexts": [{"document": "d" * 300, "text": "x" * 20000}]}]},
])
def test_every_kind_of_run_becomes_a_pdf(boss, folder, changes):
    put(folder, content=run(**changes))

    assert report(boss).status_code == 200 and report(boss, ".pdf").content.startswith(b"%PDF")


def test_the_page_and_the_report_use_the_same_words():
    import quality_report

    page = (Path(__file__).resolve().parents[3] / "frontend/src/services/quality.ts").read_text(encoding="utf-8")

    for key, (name, about) in quality_report.NAMES.items():
        assert f'key: "{key}", name: "{name}", about: "{about}"' in page


def newer():
    asked = {**question("one", **NEW), "kind": "Simple"}
    none = {**question("two", **dict.fromkeys(SCORES), **{**dict.fromkeys(NEW), "says_not_found": 0.0}), "kind": "No answer <b>"}

    return run(version=2, total=3, questions=[asked, {**asked, "id": "again", "scores": {**asked["scores"], "faithfulness": 0.5}}, none])


def test_a_newer_run_has_kinds_and_every_score(boss, folder):
    put(folder, content=newer())
    found = report(boss).json()

    assert found["kinds"][0]["kind"] == "Simple" and found["kinds"][0]["questions"] == 2
    assert found["kinds"][0]["means"]["faithfulness"] == 0.7 and found["kinds"][0]["means"]["says_not_found"] is None
    assert found["kinds"][1]["means"]["says_not_found"] == 0 and found["questions"][2]["weak"] == ["says_not_found"]
    assert found["measures"] == list(quality_runs.MEASURES) and any("without AI" in one for one in found["method"])

    text = pdf_text(report(boss, ".pdf"))
    for expected in ("Scores by kind of question", "Answer accuracy", "No answer <b>", "Says there is no answer"):
        assert expected in text


def test_an_older_run_keeps_its_six_scores(boss, folder):
    put(folder)
    found = report(boss).json()

    assert len(found["measures"]) == 6 and found["kinds"] == [] and "Answer accuracy" not in pdf_text(report(boss, ".pdf"))


def test_the_person_is_compared_with_the_answer_accuracy(boss, folder):
    put(folder, content=newer())
    judge(boss)

    assert boss.get("/api/admin/quality").json()["runs"][0]["agreement"]["correct"] == {"compared": 1, "agree": 1}
