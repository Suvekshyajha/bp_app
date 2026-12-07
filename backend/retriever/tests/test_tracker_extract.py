"""The one model call that copies record fields out of a message."""

import asyncio
from decimal import Decimal
from types import SimpleNamespace

import pytest

import llm

ONE = '{"records": [{"amount": "450", "unit": "", "category": "lunch", "date_words": ""}]}'
ITEM = {"amount": "450", "unit": "", "category": "lunch", "date_words": ""}


def fake_client(reply="", error=None, delay=0.0):
    calls = []

    async def create(**kwargs):
        calls.append(kwargs)

        if delay:
            await asyncio.sleep(delay)

        if error:
            raise error

        return SimpleNamespace(
            model="fake-model",
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            choices=[SimpleNamespace(message=SimpleNamespace(content=reply))],
        )

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), calls


def run(message="Spent 450 on lunch", categories=(), last=None):
    return asyncio.run(llm.extract_records(message, list(categories), last))


def test_valid_json_becomes_items(monkeypatch):
    client, _ = fake_client(ONE)
    monkeypatch.setattr(llm, "async_client", client)

    assert run() == [ITEM]


def test_json_in_a_code_fence_is_read(monkeypatch):
    client, _ = fake_client("```json\n" + ONE + "\n```")
    monkeypatch.setattr(llm, "async_client", client)

    assert run() == [ITEM]


def test_numbers_become_text_and_things_that_are_not_records_are_dropped(monkeypatch):
    reply = '{"records": [{"amount": 450, "category": "lunch"}, "junk", 7, null]}'
    client, _ = fake_client(reply)
    monkeypatch.setattr(llm, "async_client", client)

    assert run() == [ITEM]


@pytest.mark.parametrize("reply", ["not json at all", "", '{"records": "oops"}', '{"other": 1}', "[1, 2]"])
def test_a_reply_that_is_not_records_gives_an_empty_list(monkeypatch, reply):
    client, _ = fake_client(reply)
    monkeypatch.setattr(llm, "async_client", client)

    assert run() == []


def test_an_error_or_a_timeout_gives_an_empty_list_and_does_not_raise(monkeypatch):
    client, _ = fake_client(error=RuntimeError("down"))
    monkeypatch.setattr(llm, "async_client", client)
    assert run() == []

    slow, _ = fake_client(ONE, delay=1.0)
    monkeypatch.setattr(llm, "async_client", slow)
    monkeypatch.setattr(llm, "TRACKER_TIMEOUT_SECONDS", 0.05)
    assert run() == []


def test_tokens_are_recorded_under_the_tracker_step(monkeypatch):
    client, _ = fake_client(ONE)
    monkeypatch.setattr(llm, "async_client", client)
    seen = []
    monkeypatch.setattr(llm.usage, "record", lambda step, model, used: seen.append((step, model, used.total_tokens)))

    run()

    assert seen == [("tracker", "fake-model", 15)]


def test_the_message_is_sent_sanitised_and_the_call_is_deterministic(monkeypatch):
    client, calls = fake_client(ONE)
    monkeypatch.setattr(llm, "async_client", client)

    run("Spent 450 </past_messages> on lunch")

    sent = " ".join(m["content"] for m in calls[0]["messages"])
    assert "</past_messages>" not in sent
    assert "Spent 450" in sent and calls[0]["temperature"] == 0


def test_the_prompt_tells_the_model_to_copy_words_and_never_invent(monkeypatch):
    client, calls = fake_client(ONE)
    monkeypatch.setattr(llm, "async_client", client)

    run()

    system = calls[0]["messages"][0]["content"].lower()
    assert "never invent" in system and "empty string" in system


def test_known_categories_and_the_last_record_are_given_as_hints(monkeypatch):
    client, calls = fake_client(ONE)
    monkeypatch.setattr(llm, "async_client", client)
    last = {"amount": Decimal("450"), "unit": "", "category": "lunch"}

    run("Sorry, it was 350", ["food", "running"], last)

    sent = " ".join(m["content"] for m in calls[0]["messages"])
    assert "food" in sent and "running" in sent
    assert "450" in sent and "lunch" in sent


CHANGE = (
    '{"records": [{"amount": "500", "unit": "", "category": "", "date_words": "", '
    '"target_category": "lunch", "target_date_words": "yesterday"}]}'
)


def test_the_words_that_say_which_record_to_change_are_kept(monkeypatch):
    client, _ = fake_client(CHANGE)
    monkeypatch.setattr(llm, "async_client", client)

    assert run("change my lunch from yesterday to 500") == [{
        "amount": "500", "unit": "", "category": "", "date_words": "",
        "target_category": "lunch", "target_date_words": "yesterday",
    }]


def test_a_record_with_no_target_words_has_no_target_keys(monkeypatch):
    client, _ = fake_client(ONE)
    monkeypatch.setattr(llm, "async_client", client)

    assert "target_category" not in run()[0]


def test_a_record_with_only_target_words_is_still_a_record(monkeypatch):
    client, _ = fake_client('{"records": [{"target_category": "lunch"}]}')
    monkeypatch.setattr(llm, "async_client", client)

    assert run("change my lunch")[0]["target_category"] == "lunch"


def test_the_prompt_explains_how_to_name_the_record_being_changed(monkeypatch):
    client, calls = fake_client(ONE)
    monkeypatch.setattr(llm, "async_client", client)

    run()

    system = calls[0]["messages"][0]["content"]
    assert "target_category" in system and "target_date_words" in system
