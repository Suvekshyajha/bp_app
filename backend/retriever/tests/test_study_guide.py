"""The study guide: lines the passages support, labels written by code, Markdown the page can show."""

import asyncio
import json

import pytest

import study_gen
import study_guide


def item(n, text, name="Biology.pdf"):
    return {"id": f"{name}-{n}", "payload": {"document_id": name, "filename": name, "chunk_index": n, "page": n, "content": text}}


ONE = item(1, "Photosynthesis turns light, water and carbon dioxide into sugar inside chloroplasts.")
TWO = item(2, "Respiration releases energy from sugar in the mitochondria. It needs oxygen.")
GROUP = [ONE, TWO]


def reply(**change):
    return json.dumps({
        "title": "Photosynthesis and respiration", "summary": "Photosynthesis makes sugar and respiration releases energy.",
        "points": [
            {"text": "Photosynthesis turns light into sugar.", "chunk": 1},
            {"text": "Respiration needs oxygen.", "chunk": 2},
        ],
        "terms": [{"term": "Respiration", "meaning": "Releases energy from sugar.", "chunk": 2}],
        "questions": ["What does photosynthesis turn into sugar?"], **change,
    })


def test_the_guide_has_headings_points_with_labels_terms_and_questions():
    guide, sources = study_guide.write([("Biology.pdf", [study_guide.parse_part(reply(), GROUP)])])

    assert guide == (
        "### Photosynthesis and respiration\n\n"
        "Photosynthesis makes sugar and respiration releases energy.\n\n"
        "- Photosynthesis turns light into sugar. [C1]\n- Respiration needs oxygen. [C2]\n\n"
        "### Key terms\n\n- **Respiration**: Releases energy from sugar. [C2]\n\n"
        "### Check yourself\n\n1. What does photosynthesis turn into sugar?"
    )
    assert sources == [ONE, TWO]


def test_what_the_passage_does_not_say_is_left_out():
    part = study_guide.parse_part(reply(
        title="Mitosis", summary="Glucose was discovered by Marggraf.",
        points=[
            {"text": "Respiration needs oxygen.", "chunk": 1},              # stated in the other passage
            {"text": "Photosynthesis makes 38 sugar.", "chunk": 1},         # a number that is not there
            {"text": "Chlorophyll absorbs mostly violet wavelengths.", "chunk": 1},
            {"text": "Respiration needs oxygen.", "chunk": 9}, {"text": 5, "chunk": 1}, "text",
            {"text": "Respiration needs oxygen. [C7]", "chunk": "2"},       # only code writes labels
        ],
        terms=[{"term": "Osmosis", "meaning": "Releases energy from sugar.", "chunk": 2}], questions=["Who was Marggraf?", 3],
    ), GROUP)

    assert part == {"title": "", "summary": "", "points": [("Respiration needs oxygen.", [TWO])], "terms": [], "questions": [], "thin": True}


def points_of(*points, group=GROUP):
    return (study_guide.parse_part(reply(points=list(points)), group) or {"points": []})["points"]


def test_a_point_that_joins_two_passages_shows_both():
    text = "Photosynthesis turns light into sugar inside chloroplasts, and respiration releases energy in the mitochondria."

    assert points_of({"text": text, "chunk": 1}) == [(text, [ONE, TWO])]
    guide, sources = study_guide.write([("Biology.pdf", [study_guide.parse_part(reply(points=[{"text": text, "chunk": 1}]), GROUP)])])
    assert text + " [C1, C2]" in guide and sources == [ONE, TWO]


def test_a_point_with_the_wrong_label_gets_the_passage_that_states_it():
    assert points_of({"text": "Respiration releases energy from sugar.", "chunk": 1}) == [("Respiration releases energy from sugar.", [TWO])]


def test_two_passages_do_not_let_in_what_neither_says():
    for text in (
        "Photosynthesis inside chloroplasts and respiration in mitochondria were discovered by Priestley during experiments.",
        "Photosynthesis turns light into sugar and respiration releases 38 energy in the mitochondria.",
    ):
        assert points_of({"text": text, "chunk": 1}) == [], text


@pytest.mark.parametrize("points, partial", [
    ([{"text": "Photosynthesis turns light into sugar.", "chunk": 1}, {"text": "Respiration needs oxygen.", "chunk": 2}], False),
    ([{"text": "Respiration needs oxygen.", "chunk": 2}] + [{"text": f"Marggraf discovered glucose number {n}.", "chunk": 1} for n in range(2)], True),
])
def test_the_guide_says_when_most_of_its_points_were_lost(monkeypatch, points, partial):
    monkeypatch.setattr(study_gen.doc_retrieval, "read_document_chunks", lambda *a, **k: [
        {"document_id": "d", "items": [{**one, "payload": {**one["payload"], "content": one["payload"]["content"] * 3}} for one in GROUP],
         "total_chunks": 2, "complete": True}])

    async def ask_all(asked, system, step):
        return [reply(points=points) for _ in asked]

    monkeypatch.setattr(study_gen, "ask_all", ask_all)

    assert asyncio.run(study_guide.make("u", ["d"]))["partial"] is partial


def test_a_guide_that_cites_few_of_its_passages_is_thin():
    group = [ONE, TWO] + [item(n, "Osmosis moves water through a membrane.") for n in range(3, 6)]

    assert study_guide.parse_part(reply(), group)["thin"] is True
    assert study_guide.parse_part(reply(), GROUP)["thin"] is False


def test_a_question_about_the_document_is_left_out():
    part = study_guide.parse_part(reply(questions=["What does page 2 say about sugar?", "Why does respiration need oxygen?"]), GROUP)

    assert part["questions"] == ["Why does respiration need oxygen?"]


def test_a_reply_without_a_usable_point_gives_no_part():
    for raw in ("", "Sorry!", "[]", "{}", reply(points=[]), reply(points="none")):
        assert study_guide.parse_part(raw, GROUP) is None, raw


def test_a_broken_reply_still_gives_its_points_and_terms():
    raw = reply().replace('"title": "', '"title": ')

    part = study_guide.parse_part(raw, GROUP)

    assert [text for text, _ in part["points"]] == ["Photosynthesis turns light into sugar.", "Respiration needs oxygen."]
    assert [term for term, _, _ in part["terms"]] == ["Respiration"]


def test_several_documents_have_their_own_headings_and_labels_go_on_counting():
    other = item(1, "Mercantilism was a trade policy.", "History_[C1]_*.pdf")
    second = study_guide.parse_part(json.dumps({"points": [{"text": "Mercantilism was a trade policy.", "chunk": 1}]}), [other])

    guide, sources = study_guide.write([("Biology.pdf", [study_guide.parse_part(reply(), GROUP)]), ("History_[C1]_*.pdf", [second])])

    assert guide.index("## Biology.pdf") < guide.index("## History") < guide.index("## Key terms")
    assert "- Mercantilism was a trade policy. [C3]" in guide and "### Key points" in guide
    assert "[C1]" not in guide[guide.index("## History"):].split("\n")[0]
    assert sources == [ONE, TWO, other]
