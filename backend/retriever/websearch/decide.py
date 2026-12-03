"""When a question may go online. Code decides everything it can; only the
rest is put to a small model (turn/online.py), and "unsure" means no.

Pattern matching cannot recognise every private detail (a name, a health
problem said casually). That is why web search is off unless the user turns
it on.
"""

import json
import re
import unicodedata

from common.sanitize import clean_for_prompt, find_injection, strip_hidden_characters
from context_policy import asks_about_earlier_talk

MODES = ("auto", "always")  # anything else = off
MAX_QUERY_CHARS = 300

_PRIVATE = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.-]+"                      # email address
    r"|\d(?:[ \-.()/]{0,2}\d){8,}"                   # phone, card, id numbers
    r"|://[^\s/@]+@"                                 # a login inside an address
    r"|https?://\S+\?\S+="                           # addresses with codes in them
    r"|\b(?:password|passwd|passcode|pin|otp|api[ _-]?key|secret|token)\b\s*(?:is\b|[:=])\s*\S+"
    r"|\b(?:password|passwd|passcode|pin|otp)\s+(?=\S*\d)\S{4,}"
    r"|\b(?:sk|gsk|tvly|ghp|gho|AKIA|AIza|xox[bp])[_\-]?[A-Za-z0-9_\-]{12,}"
    r"|\b(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_]{24,}\b"
    r"|\bmy\s+(?:diagnosis|therap\w*|medication|salary|bank|password|address)\b"
    r"|\bi(?:\s+am|'m|\s+feel)\s+(?:\w+\s+)?(?:depressed|anxious|suicidal|lonely|pregnant)\b",
    re.IGNORECASE,
)
_ASKS_FOR_WEB = re.compile(
    r"\b(?:search|look(?:\s+\w+)?\s+up|find|check|browse)\b[^.?!]{0,60}\b(?:web|online|internet)\b"
    r"|\bsearch online\b|\bon the (?:web|internet)\b|\bgoogle (?:it|this|that|for)\b",
    re.IGNORECASE,
)
_SMALL_TALK = re.compile(
    r"\s*(?:hi|hello|hey|thanks|thank you|ok|okay|bye|good (?:morning|night|evening)|"
    r"great|nice|cool)[\s!.,]*",
    re.IGNORECASE,
)


def _plain(text: str) -> str:
    """Full-width letters and invisible characters must not hide anything."""

    return strip_hidden_characters(unicodedata.normalize("NFKC", text or ""))


def is_private(text: str) -> bool:
    return bool(_PRIVATE.search(_plain(text)))


def rule(question: str, mode: str, care_level: str, documents_chosen: bool) -> str:
    """"yes", "no", or "ask" (the model decides)."""

    if mode not in MODES or care_level != "normal":
        return "no"

    if is_private(question) or find_injection(question):
        return "no"

    if mode == "always" or _ASKS_FOR_WEB.search(question):
        return "yes"

    if documents_chosen or asks_about_earlier_talk(question) or _SMALL_TALK.fullmatch(question):
        return "no"

    return "ask"


def safe_query(text: str) -> str | None:
    """A query that may leave the app, or None."""

    query = " ".join(clean_for_prompt(text or "").split())[:MAX_QUERY_CHARS]

    if len(query) < 2 or is_private(query) or find_injection(query):
        return None

    return query


def read_reply(reply: str) -> str | None:
    """The model's {"web": true, "query": "..."} as a query; anything else
    means do not search."""

    try:
        data = json.loads(reply[reply.index("{"): reply.rindex("}") + 1])
    except ValueError:
        return None

    if not isinstance(data, dict) or data.get("web") is not True:
        return None

    query = data.get("query")

    return safe_query(query) if isinstance(query, str) else None
