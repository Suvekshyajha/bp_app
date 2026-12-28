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


def test_accuracy_does_not_need_passages_and_a_limit_is_not_hidden():
    assert score((), answer_accuracy=Metric(0.5)) == {"answer_accuracy": 0.5}

    class Accuracy(judge.AccuracyWithoutHiding):
        llm = SimpleNamespace()

    prompt = SimpleNamespace(input_model=dict, output_model=dict, to_string=str)

    async def limit(*_):
        raise failing(status_code=429)

    async def seven(*_):
        return SimpleNamespace(rating=7)

    Accuracy.llm.agenerate = limit
    with pytest.raises(Exception, match="from the service"):
        asyncio.run(Accuracy()._get_judge_rating(prompt, "q", "a", "r"))

    Accuracy.llm.agenerate = seven
    assert asyncio.run(Accuracy()._get_judge_rating(prompt, "q", "a", "r")) != 7


def test_saying_that_there_is_no_answer():
    def said(result):
        async def ask(prompt):
            assert "How heavy?" in prompt and "It {does} not say." in prompt
            if isinstance(result, Exception):
                raise result
            return result
        return asyncio.run(judge.Judge("m", {}, {}, ask).says_not_found("How heavy?", "It {does} not say."))

    assert said(True) == {"says_not_found": 1.0} and said(False) == {"says_not_found": 0.0}
    assert said(ValueError("not JSON")) == {"says_not_found": None}
    with pytest.raises(judge.Unavailable):
        said(failing(status_code=429))


def test_the_message_says_which_limit_and_not_whose():
    text = ("Rate limit reached for model `m` in organization `org_secret` service tier `on_demand` on requests per day (RPD): "
            "Limit 100, Used 100, Requested 1. Please try again in 14m24.5s. Need more?")

    assert judge._which_limit(text) == " It is the limit of requests per day (RPD): 100 of 100 used. Free again in 14m24.5s."
    assert judge._which_limit("something else") == ""


def test_googles_message_says_the_day_or_the_minute():
    text = "Quota exceeded for metric: x, limit: 500, model: m. quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier"

    assert judge._which_limit(text) == " It is the limit of a day (500)."


def test_the_model_decides_the_service_and_its_key():
    assert judge.service("gemini-3.5-flash-lite")[:2] == ("EVAL_GEMINI_API_KEY", judge.GEMINI_URL)
    assert judge.service("qwen/qwen3.8-27b")[:2] == ("EVAL_GROQ_API_KEY", judge.GROQ_URL)


def test_a_wrong_google_key_stops_the_run_and_another_bad_request_does_not():
    wrong = type("BadRequestError", (Exception,), {"status_code": 400})

    with pytest.raises(judge.SetupError):
        score(faithfulness=Metric(wrong("API key not valid. Please pass a valid API key.")))

    assert score(faithfulness=Metric(wrong("too long"))) == {"faithfulness": None}


class Noise(judge.NoiseInFewerCalls):
    """The judge as a table: which texts support which statements."""

    def __init__(self, table, mode="relevant"):
        self.table, self.mode, self.asked = table, mode, []

    async def _decompose_answer_into_statements(self, text, _question):
        return text.split("|")

    async def _evaluate_statement_faithfulness(self, statements, text):
        self.asked.append((tuple(statements), text))
        return [int(one in self.table[text]) for one in statements]


def noise(answer, table, mode="relevant"):
    metric = Noise(table, mode)
    found = asyncio.run(metric.ascore(user_input="q", response=answer, reference="ref", retrieved_contexts=[key for key in table if key != "ref"]))
    return found.value, metric.asked


def test_an_answer_with_nothing_wrong_needs_no_call_for_the_passages():
    assert noise("a|b", {"ref": "ab", "one": "a", "two": ""}) == (0.0, [(("a", "b"), "ref")])


def test_only_wrong_statements_are_held_against_the_passages():
    table = {"ref": ["a"], "useful": ["ref", "b"], "unrelated": ["b", "c"]}

    value, asked = noise("a|b|c|d", table)
    assert value == 0.25  # b, from the passage that also holds the reference
    assert (("b", "c", "d"), "useful") in asked
    assert noise("a|b|c|d", table, "irrelevant")[0] == 0.25  # c only: b already counts as misled by a useful passage


def test_a_left_out_statement_gives_no_score():
    metric = Noise({"ref": []})
    metric._evaluate_statement_faithfulness = lambda *_: asyncio.sleep(0, [1])

    with pytest.raises(ValueError):
        asyncio.run(metric.ascore(user_input="q", response="a|b", reference="ref", retrieved_contexts=["p"]))
