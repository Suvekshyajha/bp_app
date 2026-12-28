"""Which failures of the judge cost one score, and which stop the run. Stand-in metrics: no ragas, no key."""

import asyncio
from types import SimpleNamespace

import pytest

import judge


class Metric:
    def __init__(self, result):
        self.result, self.asked = result, []

    async def ascore(self, **given):
        self.asked.append(given)
        if isinstance(self.result, Exception):
            raise RuntimeError("wrapped by ragas") from self.result
        return SimpleNamespace(value=self.result)


def failing(**fields):
    error = Exception("from the service")
    for name, value in fields.items():
        setattr(error, name, value)
    return error


class APIConnectionError(Exception):
    """The name of the openai client's error."""


def score(contexts=("passage",), **metrics):
    return asyncio.run(judge.Judge("m", metrics, {}).score("q", "a", "r", list(contexts)))


def test_each_metric_gets_only_what_it_takes():
    relevancy, noise = Metric(0.5), Metric(0.1)

    assert score(answer_relevancy=relevancy, noise_relevant=noise) == {"answer_relevancy": 0.5, "noise_relevant": 0.1}
    assert set(relevancy.asked[0]) == {"user_input", "response"}
    assert set(noise.asked[0]) == {"user_input", "response", "reference", "retrieved_contexts"}


def test_an_unusable_reply_costs_only_that_score():
    assert score(faithfulness=Metric(ValueError("not JSON")), context_recall=Metric(1.0)) == {"faithfulness": None, "context_recall": 1.0}
    assert score(faithfulness=Metric(failing(status_code=413))) == {"faithfulness": None}


@pytest.mark.parametrize("error, kind", [
    (failing(status_code=429), judge.Unavailable), (failing(status_code=503), judge.Unavailable), (APIConnectionError(), judge.Unavailable),
    (failing(status_code=401), judge.SetupError), (failing(status_code=404), judge.SetupError),
    (failing(code=429), judge.Unavailable), (failing(code=400), judge.SetupError),  # Gemini: `code`, and 400 for a wrong key
])
def test_an_outage_a_limit_or_a_wrong_key_stops_the_run(error, kind):
    with pytest.raises(kind):
        score(faithfulness=Metric(error))


def test_a_search_that_found_nothing_scores_zero():
    """Left out, five failed searches of ten would make the average look better."""

    precision = Metric(1.0)

    assert score((), context_precision=precision, context_recall=Metric(1.0), faithfulness=Metric(1.0), noise_relevant=Metric(0.0)) == {
        "context_precision": 0.0, "context_recall": 0.0, "faithfulness": None, "noise_relevant": None,
    }
    assert precision.asked == []


def test_the_message_says_which_limit_and_not_whose():
    text = ("Rate limit reached for model `m` in organization `org_secret` service tier `on_demand` on requests per day (RPD): "
            "Limit 100, Used 100, Requested 1. Please try again in 14m24.5s. Need more?")

    assert judge._which_limit(text) == " It is the limit of requests per day (RPD): 100 of 100 used. Free again in 14m24.5s."
    assert judge._which_limit("something else") == ""
