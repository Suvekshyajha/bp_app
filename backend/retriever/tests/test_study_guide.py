"""The study guide: lines the passages support, labels written by code, Markdown the page can show."""

import json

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

    assert part == {"title": "", "summary": "", "points": [("Respiration needs oxygen.", TWO)], "terms": [], "questions": []}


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
