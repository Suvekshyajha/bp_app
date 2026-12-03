"""What of the user's other chats may enter a prompt, and how the prompt says
which source wins. Mixed-up context is what these guard against."""

import context_policy
import llm
import turn.rewrite


def hit(id, chat, role="user", score=0.8, content=None):
    return {"id": id, "score": score,
            "payload": {"conversation_id": chat, "role": role, "content": content or id}}


def select(found, question="how do I cook rice?", chosen=False, chat="now"):
    return [item["id"] for item in context_policy.select_past(found, chat, question, chosen)]


def test_this_chat_is_left_as_it_is():
    found = [hit("a", "now", "assistant", 0.51), hit("b", "now", score=0.9)]

    assert select(found) == ["a", "b"]


def test_old_answers_of_other_chats_stay_out_unless_asked_about():
    found = [hit("mine", "old"), hit("theirs", "old", "assistant")]

    assert select(found) == ["mine"]
    assert select(found, "what did you suggest last time?") == ["mine", "theirs"]


def test_a_match_far_weaker_than_the_best_is_dropped():
    found = [hit("best", "old", score=0.82), hit("close", "old", score=0.75), hit("far", "old", score=0.55)]

    assert select(found) == ["best", "close"]


def test_only_a_few_messages_come_from_other_chats():
    found = [hit(str(n), "old") for n in range(6)]

    assert select(found) == ["0", "1", "2"]


def test_with_chosen_documents_other_chats_stay_out():
    found = [hit("other", "old"), hit("here", "now")]

    assert select(found, "what is the total?", chosen=True) == ["here"]
    assert select(found, "do you remember the total I told you?", chosen=True) == ["other", "here"]


def test_a_hit_that_does_not_say_its_chat_is_kept():
    found = [{"id": "x", "score": 0.6, "payload": {"role": "assistant", "content": "x"}}]

    assert select(found) == ["x"]


def test_documents_sit_closest_to_the_question():
    past = [hit("p", "old", content="old talk")]
    document = {"id": "d", "score": 0.9, "payload": {"filename": "a.pdf", "content": "doc text", "chunk_index": 0}}

    prompt = llm.build_messages("question?", past, documents=[document])[-1]["content"]

    assert prompt.index("<past_messages>\n") < prompt.index("<document_excerpts>\n") < prompt.index("question?")


def test_the_model_is_told_which_source_wins():
    assert "Keeping sources apart" in llm.SYSTEM_PROMPT


def test_chosen_documents_are_named_as_the_only_current_ones():
    document = {"id": "d", "score": 0.9, "payload": {"filename": "a.pdf", "content": "t", "chunk_index": 0}}

    chosen = llm.build_messages("q", [], documents=[document], documents_chosen=True)[0]["content"]
    searched = llm.build_messages("q", [], documents=[document])[0]["content"]

    assert "selected for this question: a.pdf" in chosen
    assert "selected for this question" not in searched


def test_the_rewriter_leaves_a_new_topic_alone():
    assert "new topic" in turn.rewrite.REWRITE_PROMPT


def test_a_past_tense_question_counts_but_a_new_request_does_not():
    assert context_policy.asks_about_earlier_talk("what did you recommend for my knee?")
    assert context_policy.asks_about_earlier_talk("did I tell you my budget?")
    assert not context_policy.asks_about_earlier_talk("can you recommend a recipe?")
    assert not context_policy.asks_about_earlier_talk("could you tell me about rice?")
