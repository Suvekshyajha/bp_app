"""How a user's ratings change what is written for them next.

The records service gives only how often each fixed reason was picked. The sentences the model reads are the
ones below, so nothing a user can send reaches a prompt this way, and an unknown reason is ignored. They ask
for more care, never for less: every check on facts, quotes and labels stays as it is.
"""

import asyncio
import logging

import records_client
import records_pb2

logger = logging.getLogger(__name__)

MOST = 3                # sentences in one prompt
WAIT_SECONDS = 3.0      # an answer never waits longer than this for the ratings

_ADVICE = {
    "card": {
        "wrong": "Check every statement against the passage once more, and leave out what it does not clearly state.",
        "incomplete": "Make the answers complete: give every reason, step or condition the passage names.",
        "unclear": "Use simpler words and shorter sentences, and explain each term you use.",
        "off_topic": "Ask only about the main ideas of the subject, not about side details.",
        "bad_source": "Choose the quote with care: it must state the answer itself, not only be about the same subject.",
        "too_easy": "Ask harder questions: why something happens, how things are connected, or how to use an idea.",
        "too_hard": "Ask easier questions: one basic idea at a time, in simple words.",
    },
    "answer": {
        "wrong": "Check every statement against the notes once more, and leave out what they do not clearly state.",
        "incomplete": "Be more complete: cover every part of the question and every point the notes give on it.",
        "unclear": "Use simpler words and shorter sentences, and explain each term you use.",
        "off_topic": "Keep strictly to what was asked and leave out everything else.",
        "bad_source": "Choose each source with care: it must state the claim itself, not only be about the same subject.",
        "too_easy": "Go deeper: explain why and how, not only what.",
        "too_hard": "Explain it more simply, from the basics, one step at a time.",
    },
}


def advice(kind: str, counts: dict[str, int]) -> str:
    """The text to add to a prompt, "" when there is nothing to say."""

    known = {reason: count for reason, count in counts.items() if reason in _ADVICE[kind] and count > 0}
    easy, hard = known.get("too_easy", 0), known.get("too_hard", 0)

    # The two ask for opposite things: only the more frequent one counts
    if easy <= hard:
        known.pop("too_easy", None)
    if hard <= easy:
        known.pop("too_hard", None)

    picked = sorted(known, key=lambda reason: -known[reason])[:MOST]

    if not picked:
        return ""

    return "\nThis student rated earlier work. Within all the rules above:\n" + "\n".join("- " + _ADVICE[kind][reason] for reason in picked)


async def advice_for(user_id: str, kind: str) -> str:
    """`advice` from the user's newest ratings. Without the records service there is none, and the work goes on."""

    request = records_pb2.StudyRatingReasonsRequest(user_id=user_id, kind=kind)

    try:
        found = await asyncio.wait_for(asyncio.to_thread(records_client.call, "StudyRatingReasons", request), WAIT_SECONDS)
    except (records_client.RecordsUnavailable, records_client.RecordsError, TimeoutError) as error:
        logger.warning("The study ratings could not be read (%s)", type(error).__name__)
        return ""

    return advice(kind, {item.reason: item.count for item in found.reasons})
