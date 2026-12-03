"""Token use is counted per step and model: numbers only, never any text."""

import logging
from types import SimpleNamespace

import pytest

from common import usage


@pytest.fixture(autouse=True)
def clean():
    usage.reset()


def spent(prompt, completion):
    return SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion)


def test_use_is_added_up_per_step_and_model():
    usage.record("answer", "big", spent(100, 20))
    usage.record("answer", "big", spent(50, 5))
    usage.record("rewrite", "small", spent(7, 3))

    assert usage.totals() == {
        ("answer", "big"): {"calls": 2, "prompt": 150, "completion": 25},
        ("rewrite", "small"): {"calls": 1, "prompt": 7, "completion": 3},
    }


def test_each_call_is_logged_with_the_running_total(caplog):
    with caplog.at_level(logging.INFO, logger="common.usage"):
        usage.record("answer", "big", spent(100, 20))
        usage.record("answer", "big", spent(50, 5))

    assert caplog.messages[-1] == (
        "tokens step=answer model=big prompt=50 completion=5 "
        "calls=2 total_prompt=150 total_completion=25"
    )


@pytest.mark.parametrize("missing", [None, SimpleNamespace(), spent(None, None), object()])
def test_a_reply_without_usage_is_ignored(missing, caplog):
    usage.record("answer", "big", missing)

    assert usage.totals() == {} and caplog.messages == []
