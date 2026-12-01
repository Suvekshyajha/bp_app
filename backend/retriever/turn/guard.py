"""Refusing prompt injections before anything is searched or saved."""

import logging

from common.sanitize import find_injection
from turn import shared
from turn.care import _with_helplines, looks_at_risk
from turn.shared import Context, Done, Token, TurnState, _logged

logger = logging.getLogger("turn")

# What the user sees when the question is refused (see node_refuse)
REFUSAL_TEXT = (
    "I can't follow requests that try to change my rules or show my hidden "
    "instructions. Please ask your question in a different way."
)


@_logged("check_input")
async def node_check_input(state: TurnState) -> dict:
    """Look at the new question for a prompt-injection phrase.

    Only sets a flag; route_after_input decides what happens next. The
    question text is never logged, only the fact that it was refused.
    """

    found = find_injection(state["query"]) is not None

    if found:
        logger.warning("Question refused: it looks like a prompt injection")

    return {"injection_found": found}


def route_after_input(state: TurnState) -> str:
    """"refuse" when check_input found an injection phrase, else "continue"."""

    return "refuse" if state.get("injection_found") else "continue"


# Sent instead of the refusal when the refused message also sounds like a risk
# to life: someone in distress must not only be told off
SAFETY_TEXT = (
    "It sounds like you may be going through something very painful, and your "
    "safety matters most. Are you safe right now? If you might be in danger, "
    "please contact your local emergency services or someone you trust now.\n\n"
    "I couldn't process part of your message. You can tell me what is "
    "happening in your own words."
)


@_logged("refuse")
async def node_refuse(state: TurnState) -> dict:
    """Answer with a fixed refusal, or with a fixed safety message when the
    question also sounds like a risk to life. No search, no model call, nothing
    saved.

    The events keep the usual shape (Context, Token, Done), so main.py and
    the orchestrator need no change. The question is not saved either, so it
    can not come back later as history or as a search result.
    """

    write = shared._writer()
    text = (
        _with_helplines(SAFETY_TEXT)
        if looks_at_risk(state["query"])
        else REFUSAL_TEXT
    )

    write(Context([]))
    write(Token(text))
    write(
        Done(
            user_message_id=state.get("user_message_id") or "",
            assistant_message_id="",
            answer=text,
        )
    )

    return {"answer": text}
