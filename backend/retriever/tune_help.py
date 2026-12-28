"""Measures which HELP_CACHE_MAX_DISTANCE finds the right help answer and no wrong one, with the real Gemini API.

    python tune_help.py

Every text is invented. Nothing is saved and no Redis is needed: it only prints numbers. It takes about two
minutes: a free Gemini key takes a limited number of texts a minute, and the app needs some of them too.
"""

import time

import help_answers
from common.embeddings import embed_questions
from retrieval import dot

# Other wordings, with the answer they should find
SHOULD_FIND = [
    ("how can i upload my files", "upload"), ("Where do I add a new document?", "upload"), ("What kinds of files are supported?", "file_types"),
    ("how to delete a file from the library", "delete_document"), ("How do I erase a chat?", "delete_chat"), ("where is the list of facts you know", "memory"),
    ("Are my messages encrypted?", "privacy"), ("how do i enable web search", "web_search"), ("How do I add an expense?", "tracker_add"),
    ("how to create a new checklist", "new_list"), ("How can I set a budget?", "budget"), ("how do i add a journal entry", "journal_add"),
    ("How can I export my journal entries?", "journal_export"), ("how do I create flashcards from a document", "study"), ("What are spaces for?", "spaces"),
    ("how can i change my password", "password"), ("How do I sign out of other devices?", "devices"), ("how to switch to dark mode", "dark_mode"),
]
# Questions that look alike and must stay ordinary chat
SHOULD_NOT = [
    "How do I delete a file in Linux?", "How do I read a PDF in Python?", "How do I reset my Gmail password?", "What is the main idea of the document?",
    "What does the document say about deadlines?", "How do I write a good journal article?", "How can I spend less on spending sprees?", "What is a linked list?",
    "How do I study for an exam?", "What are the facts of the case in my document?", "How do I upload an image to Instagram?", "Can you summarize my documents?",
    "What is my list for the party?", "How is my budget looking?", "What is on my groceries list?", "How do I delete a branch in git?", "Can you make a quiz about France?",
    "How do I sort a list in Python?", "What is data science?", "How do I make a budget for a wedding?", "Can you translate this message?", "How do I encrypt a file with gpg?",
    "What is a file system?", "How can I memorize facts faster?", "How do I create a web app?", "What is the password policy in my document?",
]


AT_ONCE, PAUSE_SECONDS = 40, 60


def _embed(texts: list[str]) -> list[list[float]]:
    vectors: list[list[float]] = []

    for start in range(0, len(texts), AT_ONCE):
        if start:
            time.sleep(PAUSE_SECONDS)
        vectors += embed_questions(texts[start:start + AT_ONCE])

    return vectors


def main() -> None:
    ours = [(question, key) for key, entry in help_answers.ENTRIES.items() for question in entry.questions]
    asked = SHOULD_FIND + [(text, None) for text in SHOULD_NOT]
    vectors = _embed([text for text, _ in ours + asked])
    known, rows = vectors[: len(ours)], []

    for (text, want), vector in zip(asked, vectors[len(ours):]):
        distance, key = min((1 - dot(vector, other), ours[n][1]) for n, other in enumerate(known))
        rows.append((distance, text, want, key, help_answers.may_ask(text)))

    for distance, text, want, key, allowed in sorted(rows):
        print(f"{distance:.3f}  {'ok   ' if key == want else 'WRONG' if want or allowed else 'gate '} {key:16} {text}")

    print("\nlimit   found   wrong answers")
    for step in range(2, 32, 2):
        hits = [(want, key) for distance, _, want, key, allowed in rows if allowed and distance <= step / 100]
        print(f"{step / 100:.2f}   {sum(w == k for w, k in hits):2}/{len(SHOULD_FIND)}   {sum(w != k for w, k in hits)}")


if __name__ == "__main__":
    main()
