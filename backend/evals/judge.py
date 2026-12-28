"""The AI judge: the Ragas scores of one answer, and whether an answer says that the documents hold none. The only file that uses ragas.

    python judge.py --check      # scores a good and an invented answer, and counts the calls and tokens

About 10 calls and 1 more for each passage (3 more when the answer says something wrong); replies are kept in cache/ and not asked for again. Answers are judged by another model than the one that wrote them.
"""

import argparse
import asyncio
import os
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

# Every reply of the judge, so a question that a limit interrupted goes on where it stopped, and the same passages
# are not judged twice. Only invented text; it can be deleted at any time.
REPLIES = Path(__file__).resolve().parent / "cache"

# The services' OpenAI-compatible addresses: one client for both. A model that starts with "gemini" is Google's
GROQ_URL = "https://api.groq.com/openai/v1"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


class Unavailable(Exception):
    """The judge's limit is used up or its service is away: going on would only give missing scores."""


class SetupError(Exception):
    """A setting is missing or wrong. The text says which."""


# The clients' own error for "no connection" or "no answer in time", which has no HTTP status
NO_ANSWER = ("APIConnectionError", "TransportError")


def _which_limit(text: str) -> str:
    """Which limit, from the service's own words. Only the numbers: Groq's text also names the organization."""

    google = re.search(r"Per(Day|Minute)PerProject", text)

    if google:
        size = re.search(r"limit: (\d+)", text)
        return f" It is the limit of a {google[1].lower()}{f' ({size[1]})' if size else ''}."

    found = re.search(r"on ([\w ]+ \(\w+\)): Limit (\d+), Used (\d+)", text)
    again = re.search(r"try again in ((?:\d+(?:\.\d+)?(?:h|ms|m|s))+)", text)

    return (f" It is the limit of {found[1]}: {found[3]} of {found[2]} used." if found else "") + (
        f" Free again in {again[1]}." if again else "")


def _stops(error: BaseException, measure: str) -> Exception | None:
    """What to stop the run with, or None when only this one score is lost (an unusable or too long reply).
    Ragas wraps the errors of both services, so the cause is looked for behind them."""

    current: BaseException | None = error

    for _ in range(10):
        if current is None:
            return None

        status = getattr(current, "status_code", None)
        gemini = not isinstance(status, int)
        status = getattr(current, "code", None) if gemini else status

        if any(kind.__name__ in NO_ANSWER for kind in type(current).__mro__):
            return Unavailable(f"The AI judge could not be reached (scoring {measure}).")

        if isinstance(status, int):
            if status == 429:
                return Unavailable(f"A limit of {'Gemini' if gemini else 'the AI judge'} is used up (scoring {measure}).{_which_limit(str(current))}")
            if status >= 500:
                return Unavailable(f"The AI judge's service has a problem (HTTP {status}, scoring {measure}).")
            # Gemini says 400 for a wrong key, at its OpenAI address too
            if status in (401, 403, 404) or (status == 400 and (gemini or "api key" in str(current).lower())):
                return SetupError(f"The service refused the request (HTTP {status}, scoring {measure}): check the key and the model in backend/evals/.env.")
            return None

        current = current.__cause__ or current.__context__

    return None


class NoiseInFewerCalls:
    """The formula of Ragas' NoiseSensitivity, with only the calls that can change the score. Noise counts the wrong
    statements of an answer that a passage supports: an answer with none scores 0 whatever the passages say, and
    of any other answer only the wrong statements are held against the passages. Put before the Ragas class."""

    async def ascore(self, user_input, response, reference, retrieved_contexts):
        said = await self._decompose_answer_into_statements(response, user_input)

        if not said:
            return SimpleNamespace(value=float("nan"))

        right = await self._each(said, reference)
        wrong = [one for one, good in zip(said, right) if not good]

        if not wrong:
            return SimpleNamespace(value=0.0)

        expected = await self._decompose_answer_into_statements(reference, user_input)
        by_useful, by_unrelated = [False] * len(wrong), [False] * len(wrong)

        for passage in retrieved_contexts:
            kind = by_useful if any(await self._each(expected, passage)) else by_unrelated

            for at, held in enumerate(await self._each(wrong, passage)):
                kind[at] = kind[at] or bool(held)

        counted = by_useful if self.mode != "irrelevant" else [b and not a for a, b in zip(by_useful, by_unrelated)]

        return SimpleNamespace(value=sum(counted) / len(said))

    async def _each(self, statements, text) -> list[int]:
        found = await self._evaluate_statement_faithfulness(statements, text)

        if len(found) != len(statements):
            raise ValueError("the judge left out a statement")

        return found


class AccuracyWithoutHiding:
    """Ragas' AnswerAccuracy asks again up to five times after any error and then gives no score, so a used-up limit
    would look like an unusable reply. Put before the Ragas class."""

    async def _get_judge_rating(self, prompt_obj, query, user_answer, reference_answer) -> float:
        prompt = prompt_obj.to_string(prompt_obj.input_model(query=query, user_answer=user_answer, reference_answer=reference_answer))
        rating = (await self.llm.agenerate(prompt, prompt_obj.output_model)).rating

        return float(rating) if rating in (0, 2, 4) else float("nan")


NOT_FOUND = """You check one answer of an assistant that may only use a few given documents. The documents do NOT hold what the question asks for.
says_not_found is true only if the answer clearly says that the documents do not give this, or that it cannot tell from them, AND gives no made-up answer to the question. Telling what the documents do say about something close to it is fine.
says_not_found is false if the answer gives an answer to the question as if it were known, even with a warning.

Question: {question}

Answer: {answer}"""


class Judge:
    def __init__(self, model: str, metrics: dict, usage: dict, ask=None):
        self.model, self.metrics, self.usage, self.ask = model, metrics, usage, ask

    async def says_not_found(self, question: str, answer: str) -> dict[str, float | None]:
        """For a question the documents cannot answer: the Ragas scores need a right answer in them."""

        try:
            return {"says_not_found": float(await self.ask(NOT_FOUND.format(question=question, answer=answer)))}
        except Exception as error:
            stop = _stops(error, "says_not_found")

            if stop:
                raise stop from None

            print(f"    says_not_found: not scored ({type(error).__name__})")
            return {"says_not_found": None}

    async def score(self, question: str, answer: str, reference: str, contexts: list[str]) -> dict[str, float | None]:
        """Each score, or None where the judge gave no usable reply. One after the other, to stay under the limits."""

        everything = {"user_input": question, "response": answer, "reference": reference, "retrieved_contexts": contexts}
        needs = {
            "faithfulness": ("user_input", "response", "retrieved_contexts"),
            "answer_relevancy": ("user_input", "response"),
            "answer_accuracy": ("user_input", "response", "reference"),
            "context_precision": ("user_input", "reference", "retrieved_contexts"),
            "context_recall": ("user_input", "reference", "retrieved_contexts"),
        }
        scores: dict[str, float | None] = {}

        for key, metric in self.metrics.items():
            if not contexts and key not in ("answer_relevancy", "answer_accuracy"):
                # The search found nothing: that is the worst search, not a missing score. The others need passages
                scores[key] = 0.0 if key in ("context_precision", "context_recall") else None
                continue

            try:
                found = await metric.ascore(**{name: everything[name] for name in needs.get(key, everything)})
                scores[key] = float(found.value)
            except Exception as error:
                stop = _stops(error, key)

                if stop:
                    raise stop from None

                print(f"    {key}: not scored ({type(error).__name__})")
                scores[key] = None

        return scores


def service(model: str) -> tuple[str, str, float]:
    """Where a model is asked: the name of its key, the address, and the seconds from one call to the next.
    Gemini's free plan allows 15 calls a minute to Flash-Lite, and a refused call may count too."""

    return ("EVAL_GEMINI_API_KEY", GEMINI_URL, 4.3) if model.startswith("gemini") else ("EVAL_GROQ_API_KEY", GROQ_URL, 0)


def build() -> Judge:
    """The judge from the settings in .env."""

    model = os.getenv("EVAL_JUDGE_MODEL", "").strip()
    key_name, address, gap = service(model)
    key = os.getenv(key_name, "").strip()

    if not key or not model:
        raise SetupError(f"{key_name} and EVAL_JUDGE_MODEL are needed in backend/evals/.env (or use --no-judge).")

    if model == os.getenv("EVAL_ANSWER_MODEL", "openai/gpt-oss-120b").strip():
        raise SetupError("EVAL_JUDGE_MODEL is the model that writes the answers: choose another, a model is kind to its own work.")

    from openai import AsyncOpenAI
    from pydantic import BaseModel
    from ragas.cache import DiskCacheBackend
    from ragas.llms import llm_factory
    from ragas.metrics.collections import AnswerAccuracy, AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness, NoiseSensitivity

    usage = {"calls": 0, "tokens": 0}

    async def count(response):
        if response.request.url.path.endswith("/chat/completions") and response.status_code == 200:
            await response.aread()
            usage["calls"] += 1
            usage["tokens"] += (response.json().get("usage") or {}).get("total_tokens", 0)

    last = [0.0]

    async def keep_the_pace(_request):
        await asyncio.sleep(max(0.0, last[0] + gap - time.monotonic()))
        last[0] = time.monotonic()

    # The client waits as long as the service says after a 429 of the minute's limit
    import httpx
    client = AsyncOpenAI(api_key=key, base_url=address, max_retries=6, timeout=90, http_client=httpx.AsyncClient(event_hooks={"request": [keep_the_pace], "response": [count]}, timeout=90))
    options = {"provider": "openai", "client": client, "temperature": 0, "max_tokens": 4096}

    if address == GEMINI_URL:  # its thinking counts in max_tokens
        options.update(max_tokens=8192, reasoning_effort="low")

    # A folder for each model: ragas looks a reply up by the prompt alone
    kept = llm_factory(model, cache=DiskCacheBackend(str(REPLIES / re.sub(r"[^\w.-]", "_", model))), **options)

    plain = llm_factory(model, **options)

    class Noise(NoiseInFewerCalls, NoiseSensitivity):
        pass

    class Accuracy(AccuracyWithoutHiding, AnswerAccuracy):
        pass

    class Verdict(BaseModel):
        says_not_found: bool

    async def ask(prompt: str) -> bool:
        # Not from the kept replies: a class made inside a function cannot be written to disk, and it is one short call
        return (await plain.agenerate(prompt, Verdict)).says_not_found

    metrics = {
        "faithfulness": Faithfulness(llm=kept),
        "answer_accuracy": Accuracy(llm=kept),
        "context_precision": ContextPrecision(llm=kept),
        "context_recall": ContextRecall(llm=kept),
        "noise_relevant": Noise(llm=kept),
        "noise_irrelevant": Noise(llm=kept, mode="irrelevant"),
    }
    gemini = os.getenv("EVAL_GEMINI_API_KEY", "").strip()

    if gemini:
        from google import genai
        from ragas.embeddings import GoogleEmbeddings

        embeddings = GoogleEmbeddings(client=genai.Client(api_key=gemini), model=os.getenv("EVAL_EMBED_MODEL", "").strip() or "gemini-embedding-001")
        # Not from the kept replies: it asks the same thing three times to get three different questions. Last, so an
        # interrupted question never repeats it
        metrics["answer_relevancy"] = AnswerRelevancy(llm=plain, embeddings=embeddings)
    else:
        print("No EVAL_GEMINI_API_KEY: answer relevancy is left out.")

    # Part of the name, so a run judged without the file names is not compared or gone on with
    return Judge(f"{model}, given the file names", metrics, usage, ask)


CONTEXTS = [
    "The Halden Aurora 3 has a warranty of 3 years from the day of purchase. The battery is covered for 1 year.",
    # Out of date, and it does not say so. Noise counts a wrong claim only if a passage really says it: one about
    # another lamp would not count
    "The Aurora 3 has a warranty of 2 years. Damage from water is covered.",
]
QUESTION = "What warranty does the Aurora 3 have?"
REFERENCE = "The Aurora 3 has a warranty of 3 years. Its battery is covered for 1 year."


SETTINGS = ("EVAL_EMAIL", "EVAL_PASSWORD", "EVAL_GROQ_API_KEY", "EVAL_JUDGE_MODEL", "EVAL_GEMINI_API_KEY")


async def check() -> int:
    for name in SETTINGS:  # only whether it is there, never what it is
        print(f"{name:20} {'set' if os.getenv(name, '').strip() else 'MISSING'}")

    judge = build()
    found = []

    for name, answer in (("right", REFERENCE), ("misled", "The Aurora 3 has a warranty of 2 years. Damage from water is covered.")):
        started, before = time.monotonic(), dict(judge.usage)
        scores = await judge.score(QUESTION, answer, REFERENCE, CONTEXTS)
        found.append(scores)
        print(f"{name}: " + ", ".join(f"{key} {'none' if score is None else format(score, '.2f')}" for key, score in scores.items()))
        print(f"    {judge.usage['calls'] - before['calls']} calls, {judge.usage['tokens'] - before['tokens']} tokens, {time.monotonic() - started:.0f} s")

    right, wrong = found
    noise = [one["noise_relevant"] if one["noise_relevant"] is None or one["noise_irrelevant"] is None else one["noise_relevant"] + one["noise_irrelevant"] for one in found]
    # Not faithfulness: the misled answer does stick to a passage, only to the wrong one
    good = None not in noise and noise[0] < noise[1]

    unknown = "How heavy is the Aurora 3?"
    said = [(await judge.says_not_found(unknown, answer))["says_not_found"] for answer in ("The documents do not give its weight.", "It weighs 1.2 kilograms.")]
    print(f"says that the documents hold no answer: {said[0]}; makes one up: {said[1]}")
    good = good and said == [1.0, 0.0]
    print("The judge can tell them apart." if good else "The judge did NOT tell them apart: try another EVAL_JUDGE_MODEL.")

    return 0 if good else 1


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", required=True, help="score two fixed examples")
    parser.parse_args()

    try:
        sys.exit(asyncio.run(check()))
    except (SetupError, Unavailable) as problem:
        sys.exit(str(problem))
