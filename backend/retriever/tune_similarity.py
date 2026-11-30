"""Measures which RETRIEVAL_MIN_SIMILARITY separates related from unrelated
messages for the current embedding model, using the real Gemini API.

    python tune_similarity.py

Every text here is invented. Nothing is read from or saved to a database or
Qdrant, and nothing is changed: it only prints numbers. Add pairs that look
like your users' messages (and their languages) for a better answer.
"""

from common.embeddings import embed_messages, embed_query
from retrieval import dot

# (stored message, a later question that should find it)
PAIRS = [
    ("My dog's name is Bruno.", "What is my dog called?"),
    ("My grandfather passed away yesterday.", "What did I tell you about my grandfather?"),
    ("I am allergic to peanuts.", "Is there any food I should avoid?"),
    ("I work as a nurse at a hospital in Pokhara.", "What is my job?"),
    ("My exam is on the 12th of December.", "When is my test?"),
    ("I had a fever and a sore throat last night.", "How has my temperature been?"),
    ("I am learning to play the guitar.", "Which instrument am I practising?"),
    ("My sister is getting married in spring.", "Do you remember my family's news?"),
    ("The project uses FastAPI and React.", "What framework is my backend written in?"),
    ("I broke my leg in a motorbike accident.", "Why can't I walk well?"),
]


def main() -> None:
    stored = [vector["dense"] for vector in embed_messages([p[0] for p in PAIRS])]
    related: list[float] = []
    unrelated: list[float] = []

    for index, (message, question) in enumerate(PAIRS):
        query = embed_query(question)["dense"]

        for other, vector in enumerate(stored):
            (related if other == index else unrelated).append(dot(query, vector))

        print(f"{related[-1]:.3f}  {question}")

    print(f"\nRelated:   lowest {min(related):.3f}, highest {max(related):.3f}")
    print(f"Unrelated: lowest {min(unrelated):.3f}, highest {max(unrelated):.3f}\n")
    print("threshold  related found  unrelated let in")

    best = None

    for step in range(40, 81, 2):
        threshold = step / 100
        found = sum(score >= threshold for score in related) / len(related)
        noise = sum(score >= threshold for score in unrelated) / len(unrelated)
        print(f"   {threshold:.2f}      {found:6.0%}          {noise:6.0%}")

        # Finding a memory matters a little more than keeping noise out
        score = 2 * found - noise

        if best is None or score >= best[0]:
            best = (score, threshold)

    print(f"\nSuggested: RETRIEVAL_MIN_SIMILARITY={best[1]:.2f}")


if __name__ == "__main__":
    main()
