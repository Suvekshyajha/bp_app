"""Which of the user's past messages may enter a prompt (no model call).

Search covers all of a user's chats, so something that only resembles the
question can arrive from an unrelated one and get mixed into the answer.
Messages of the current chat pass. For OTHER chats:
- with documents chosen, none: the question is about those documents;
- the assistant's old answers, none: long, topic-bound, and not facts about
  the user;
- only matches close to the best one, and only a few.
A question that asks about earlier talk lifts the first two.
"""

import os
import re

# How far below the best match of another chat a second one may score
SCORE_MARGIN = float(os.getenv("PAST_SCORE_MARGIN", "0.12"))
MAX_OTHER_CHAT_MESSAGES = int(os.getenv("MAX_OTHER_CHAT_MESSAGES", "3"))

_ASKS_ABOUT_EARLIER = re.compile(
    r"\b(remember|recall|remind me|earlier|previous(ly)?|last time|the other day|"
    r"(other|another|last|past) (chat|conversation)s?|"
    r"(we|i|you) (\w+ )?(talked|discussed|spoke|told|said|mentioned|asked|"
    r"suggested|recommended|gave|wrote|decided)|"
    r"did (we|i|you) (\w+ )?(talk|discuss|tell|say|mention|ask|suggest|recommend|"
    r"give|write|decide))\b",
    re.IGNORECASE,
)


def asks_about_earlier_talk(question: str) -> bool:
    return bool(_ASKS_ABOUT_EARLIER.search(question or ""))


def select_past(found: list[dict], conversation_id: str, question: str,
                documents_chosen: bool) -> list[dict]:
    """`found` (best match first) without what should not reach the model."""

    recalling = asks_about_earlier_talk(question)

    def elsewhere(item: dict) -> bool:
        chat = item.get("payload", {}).get("conversation_id")
        return bool(chat) and chat != conversation_id

    allowed = [
        item for item in found
        if not elsewhere(item)
        or recalling
        or (not documents_chosen and item.get("payload", {}).get("role") != "assistant")
    ]

    best = max((item.get("score", 0) for item in allowed if elsewhere(item)), default=0)
    kept: list[dict] = []
    others = 0

    for item in allowed:
        if elsewhere(item):
            if item.get("score", 0) < best - SCORE_MARGIN or others >= MAX_OTHER_CHAT_MESSAGES:
                continue
            others += 1

        kept.append(item)

    return kept
