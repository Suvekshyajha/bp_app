"""Reading a request to make a Tracker list, by code: no model call.

"add a new list" -> ask the name -> ask whether it is a checklist -> create.
What the message already says is not asked again.
"""

import re

import tracker_lists

NAME_QUESTION = "What should the new list be called?"
CANCELLED = "Okay, I did not create a list."
MAX_ANSWER_CHARS = 60

_CHECK_QUESTION = (
    'Should "{name}" be a checklist? A checklist lets you tick items off as you get them done, '
    "which suits shopping or to-do items. Reply yes or no."
)
_CHECK_ASKED = re.compile(r'^Should "(?P<name>[^"]+)" be a checklist\?')

_REQUEST = re.compile(
    r"^(?:(?:please|can you|could you|i want to|i need to|i want you to|let'?s)\s+)*"
    r"(?:create|make|add|start|set up)\s+(?:me\s+)?(?:(?:a|an|another|one\s+more)\s+)?(?:new\s+)?"
    r"(?P<words>(?:(?:tracker|workout|gym|exercise|spending|expense|shopping|check)\s+)*)"
    r"(?P<noun>checklist|list)(?:\s+(?:in|on)\s+(?:the\s+|my\s+)?tracker)?(?P<rest>.*)$",
    re.IGNORECASE,
)
_ADD = re.compile(
    r"^(?:(?:please|can you|can yo|could you|i want to|i need to|i would like to)\s+)*(?:add|put|include|insert)\s+(?P<what>.+?)\s+"
    r"(?:to|on|in|into)\s+(?:the\s+|my\s+)?(?P<list>.+?)(?P<suffix>\s+(?:check\s?list|list))?(?:\s+(?:please|too|as well))?$",
    re.IGNORECASE,
)
_SOME_ITEM = re.compile(r"^(?:(?:a|an|some|one)\s+)?(?:new\s+)?(?:items?|things?|something)$", re.IGNORECASE)
_TYPOS = re.compile(r"\b(?:lsit|lits|lis t)\b", re.IGNORECASE)
_NOT_CHECKLIST = re.compile(r"[\s,]*\b(?:(?:but|and)\s+)?(?:not|no|without)\s+(?:a\s+)?check\s?list$", re.IGNORECASE)
_CHECKLIST = re.compile(
    r"[\s,]*\b(?:(?:and\s+)?(?:make it|as|with)\s+)?(?:a\s+)?(?:check\s?list|tick[\s-]?off(?:\s+list)?|to-?do\s+list)$",
    re.IGNORECASE,
)
_YES = {"yes", "yeah", "yep", "sure", "ok", "okay", "yes please", "checklist", "a checklist", "yes checklist"}
_NO = {"no", "nope", "no thanks", "not a checklist", "normal", "a normal list", "no checklist"}
_YES_WORDS = {"yes", "yeah", "yep", "sure", "ok", "okay"}
# "no name it lunch", "yes, call it Meals", "no it's called Trips"
_ANSWER_WITH_NAME = re.compile(
    r"^(?P<yn>yes|yeah|yep|sure|ok|okay|no|nope)\b[\s,.]*(?:and\s+|but\s+)?(?:please\s+)?"
    r"(?:(?:name|call)\s+it|it'?s\s+(?:called|named)|its\s+(?:called|named)|named|called|the\s+name\s+is)\s+(?P<name>.+)$",
    re.IGNORECASE,
)
_CANCEL = {"cancel", "never mind", "nevermind", "stop", "forget it"}
# Talk and commands, told apart from items that merely start the same way
# ("no sugar biscuits" and "can of beans" are items)
_CHATTER = {"thanks", "thank", "you", "ok", "okay", "yes", "no", "nope", "sure", "hi", "hello", "hey", "nothing", "none",
            "cancel", "stop", "please", "bye", "good", "great", "nice", "cool", "fine", "not", "now", "never", "mind",
            "nevermind", "forget", "it", "that", "wait", "help", "much", "so"}
_COMMAND = re.compile(
    r"^(?:delete|remove|clear|show|what|why|how|who|when|where|(?:can|could|will|would) (?:you|i|we)|i (?:am|dont|don't|do not|changed)"
    r"|you |dont|don't|do not|no (?:thanks|need|more)|never ?mind|forget )\b"
)
_LEAD = re.compile(r"^(?:(?:please|also|and|then|add|i want|i need|i would like|get me|buy)\s+)+", re.IGNORECASE)
_TAIL = re.compile(r"(?:\s+(?:please|too|as well))+$", re.IGNORECASE)


def is_talk(text: str) -> bool:
    words = _clean(text).casefold().replace(",", " ").split()

    return not words or set(words) <= _CHATTER or bool(_COMMAND.match(" ".join(words)))


def without_politeness(text: str) -> str:
    """"also add eggs please" is "eggs"."""

    return _TAIL.sub("", _LEAD.sub("", _clean(text)))


def _clean(text: str) -> str:
    return _TYPOS.sub("list", " ".join(text.split()).rstrip(".!"))


def _without_checklist(text: str) -> tuple[str, bool | None]:
    """The text with a trailing "checklist" taken off, and what it said."""

    for pattern, said in ((_NOT_CHECKLIST, False), (_CHECKLIST, True)):
        found = pattern.search(text)

        if found:
            return text[: found.start()], said

    return text, None


def _name(text: str) -> str:
    name = text.replace('"', "").strip(" ,:'")

    return name[:1].upper() + name[1:]


# "... with elements milk and eggs": what follows is the items, not the name.
# Plain "with" counts only before several things, so "Trip with friends" is a name
_ITEMS = re.compile(
    r"[\s,]+(?:(?:with|containing|having)\s+(?:the\s+)?(?:elements?|items?|things?)\b\s*:?"
    r"|containing\b|and\s+add\b|with(?=\s+[^,]+(?:,|\s+and\s+)))\s*(?P<items>.+)$",
    re.IGNORECASE,
)


# Settings said after the name: "Groceries: spending list, checklist ON, no budget, no items"
_SPEC_SPLIT = re.compile(r"\s*[:\-–—]\s+|:\s*")
_SPEC_KIND = {"spending list": "spending", "spending": "spending", "expense list": "spending", "expenses list": "spending",
              "workout list": "workout", "workout": "workout", "gym list": "workout", "exercise list": "workout"}
_SPEC_ON = {"checklist", "a checklist", "checklist on", "checklist yes", "checklist true", "check list on", "with checklist",
            "as a checklist", "tick off", "tick-off list", "to-do list", "todo list"}
_SPEC_OFF = {"checklist off", "checklist no", "checklist false", "no checklist", "not a checklist", "without checklist",
             "without a checklist", "check list off", "normal list", "plain list"}
# Said but there is nothing to do: a new list is empty and has no budget
_SPEC_NOTHING = {"no budget", "without budget", "without a budget", "no items", "no item", "empty", "no records",
                 "without items", "no entries", "blank"}


def _split_spec(text: str) -> tuple[str, bool | None, str | None] | None:
    """"Groceries: spending list, checklist ON, no budget, no items" ->
    ("Groceries", True, "spending"). None unless the name is followed by a
    colon and settings that ALL mean something, so "Trip: Paris" stays a name
    and nothing is guessed. A workout list that is a checklist is not a thing."""

    parts = _SPEC_SPLIT.split(text, maxsplit=1)

    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        return None

    checklist: bool | None = None
    kind: str | None = None

    for raw in parts[1].casefold().split(","):
        word = " ".join(raw.split()).strip(" .")

        if word in _SPEC_NOTHING or not word:
            continue
        if word in _SPEC_KIND:
            kind = _SPEC_KIND[word]
        elif word in _SPEC_ON or word in _SPEC_OFF:
            said = word in _SPEC_ON

            if checklist is not None and checklist != said:
                return None  # said both ways

            checklist = said
        else:
            return None

    if kind == "workout" and checklist:
        return None

    return parts[0].strip(), checklist, kind


# "Lunch for spending", "Gym as a workout list": what kind of list is named after the name
_KIND_WORD = r"(?P<kind>spending|expenses?|money|workouts?|exercises?|gym)"
_KIND_TAIL = re.compile(rf"\s+(?:for|as)\s+(?:a\s+|an\s+|my\s+|the\s+)?{_KIND_WORD}(?:\s+(?:check\s?)?list)?$", re.IGNORECASE)
_FOR_NAME = re.compile(rf"^for\s+(?P<name>.+?)\s+(?:for|as)\s+(?:a\s+|an\s+|my\s+|the\s+)?{_KIND_WORD}(?:\s+(?:check\s?)?list)?$", re.IGNORECASE)


def _split_kind(name: str) -> tuple[str, str | None]:
    """("Lunch", "spending") for "Lunch for spending"; the name alone when no kind is said."""

    found = _KIND_TAIL.search(name)

    if not found or not name[: found.start()].strip():
        return name, None

    kind = "workout" if found["kind"].casefold().startswith(("workout", "exercise", "gym")) else "spending"

    return name[: found.start()].strip(), kind


# A list named only with words like these is for workouts, unless the user said it is for spending.
# "Gym equipment" or "Odd: workout list, checklist on" is not: the name says more than a workout.
_WORKOUT_CORE = frozenset({"gym", "workout", "workouts", "exercise", "exercises", "fitness", "training", "running", "yoga", "cardio", "lifting"})
_WORKOUT_PLAIN = _WORKOUT_CORE | {"log", "tracker", "routine", "session", "sessions", "my", "daily", "the"}
_SAID_SPENDING = re.compile(r"\b(?:spending|expenses?|shopping|money)\b", re.IGNORECASE)


def _names_a_workout(name: str, said: str) -> bool:
    words = re.findall(r"[a-z]+", name.casefold())

    return (
        bool(words) and any(word in _WORKOUT_CORE for word in words)
        and all(word in _WORKOUT_PLAIN for word in words)
        and not _SAID_SPENDING.search(said)
    )


def read_request(message: str) -> dict | None:
    """{"name", "checklist", "kind"} for a request to make a list, else None.
    A name or checklist not said is None. "a list of movies" is not a request."""

    found = _REQUEST.match(_clean(message))

    if not found:
        return None

    words = found["words"].casefold().split()
    rest, checklist = _without_checklist(found["rest"])
    rest = rest.strip(" ,")
    name = None
    items = ""
    given = _ITEMS.search(rest)

    if given:
        rest, items = rest[: given.start()].strip(" ,"), given["items"]
        checklist = True if checklist is None else checklist

    if rest:
        called = re.match(r"^(?:called|named)\s+(.+)$", rest, re.IGNORECASE)

        # "a new list shopping list": the second "... list" is its name
        bare = re.match(r"^(?!(?:of|for|in|on|with|about|to)\b)([\w' -]{1,40}?)\s+list$", rest, re.IGNORECASE)

        spoken = _FOR_NAME.match(rest)

        if called:
            spec = _split_spec(called[1])

            if spec:
                name = _name(spec[0]) or None
                checklist = spec[1] if spec[1] is not None else checklist
                words += ["workout"] if spec[2] == "workout" else []
            else:
                short, said_kind = _split_kind(called[1])
                name = _name(short) or None
                words += ["workout"] if said_kind == "workout" else []
        elif spoken:  # "another list for Lunch for spending"
            short, said_kind = _split_kind(f"{spoken['name']} for {spoken['kind']}")
            name = _name(short) or None
            words += ["workout"] if said_kind == "workout" else []
        elif bare and re.search(r"\bnew\b", message, re.IGNORECASE):
            name = _name(bare[1])
            words += bare[1].casefold().split()
        else:
            return None

    if found["noun"].casefold() == "checklist" or "check" in words or "shopping" in words:
        checklist = True if checklist is None else checklist

    kind = "spending"

    if checklist is not True and {"workout", "gym", "exercise"} & set(words):
        kind, checklist = "workout", False
    elif name and checklist is not True and _names_a_workout(name, message):
        # "create a list called Gym" is a workout list unless the user said spending
        kind, checklist = "workout", False

    return {"name": name, "checklist": checklist, "kind": kind, "items": items}


def read_add(message: str) -> tuple[str, str, bool] | None:
    """(what to add, the list's name, whether "list" was said) for "add ... to
    X". What is "" when no item is named ("add an item"). Without "list", X
    counts only when the user has a list of that name."""

    found = _ADD.match(_clean(message))

    if not found:
        return None

    what = found["what"].strip()

    return ("" if _SOME_ITEM.match(what) else what), found["list"].strip(), bool(found["suffix"])


def plain_items(text: str) -> list[str]:
    """"milk, eggs and rice" as items; [] when it has a number or is a sentence."""

    if is_talk(text):
        return []

    text = without_politeness(text)
    items = [part.strip(" .!").casefold() for part in re.split(r",|\band\b", text) if part.strip(" .!")]
    items = [re.sub(r"^(?:a|an|some|the)\s+", "", item) for item in items]

    if any(char.isdigit() for char in text) or "?" in text or any(len(item.split()) > 6 or len(item) > 40 for item in items):
        return []

    return items


def _create(user_id: str, name: str, kind: str, checklist: bool) -> str:
    if tracker_lists.create_list(user_id, name, kind, checklist) is None:
        return _refusal(user_id, name) or "I could not create that list."

    what = "workout list" if kind == "workout" else "checklist" if checklist else "list"

    return f'Done. I created the {what} "{name}". You can find it on the Tracker page.'


def _refusal(user_id: str, name: str) -> str | None:
    """Why a list with this name cannot be made, if it cannot."""

    if len(name) > tracker_lists.MAX_NAME_CHARS:
        return f"A list name can be at most {tracker_lists.MAX_NAME_CHARS} characters."

    lists = tracker_lists.all_lists(user_id)

    if any(entry["name"].casefold() == name.casefold() for entry in lists):
        return f'You already have a list called "{name}".'

    if len(lists) >= tracker_lists.MAX_LISTS_PER_USER:
        return "You have the most lists allowed. Delete one on the Tracker page first."

    return None


def _next(user_id: str, wanted: dict) -> str:
    """Ask for what is still missing, or create the list."""

    if wanted["name"] is None:
        return NAME_QUESTION

    refusal = _refusal(user_id, wanted["name"])

    if refusal:
        return refusal

    if wanted["checklist"] is None:
        return _CHECK_QUESTION.format(name=wanted["name"])

    return _create(user_id, wanted["name"], wanted["kind"], wanted["checklist"])


def create_with_items(user_id: str, wanted: dict) -> str | None:
    """Make the list a request names together with its items. The reply when it
    could not be made, else None: the items are then offered for approval."""

    refusal = _refusal(user_id, wanted["name"])

    if refusal:
        return refusal

    made = _create(user_id, wanted["name"], wanted["kind"], wanted["checklist"])

    if wanted["checklist"] and plain_items(wanted["items"]):
        return None

    return f"{made} I could not read the items, so add them one message at a time."


def reply(user_id: str, message: str, history: list[dict]) -> str | None:
    """The fixed reply when this message is about making a list, else None.
    May create the list. `history` is the last messages before this one."""

    wanted = read_request(message)

    if wanted:
        return _next(user_id, wanted)

    answer = _clean(message)

    if not answer or len(answer) > MAX_ANSWER_CHARS or "?" in answer or not history:
        return None

    last = history[-1]

    if last["role"] != "assistant":
        return None

    asked = _CHECK_ASKED.match(last["content"])
    word = answer.casefold().replace(",", "")

    if last["content"] != NAME_QUESTION and not asked:
        return None

    if word in _CANCEL:
        return CANCELLED

    if asked:
        named = _ANSWER_WITH_NAME.match(answer)

        if named:  # "no name it lunch": the answer and the name in one
            name = _name(named["name"])

            if name and not is_talk(name):
                return _next(user_id, {"name": name, "checklist": named["yn"].casefold() in _YES_WORDS, "kind": "spending"})

        if word not in _YES | _NO:
            return None

        return _create(user_id, asked["name"], "spending", word in _YES)

    # the name: what the first request said about the kind of list still counts
    before = read_request(history[-2]["content"]) if len(history) > 1 else None
    wanted = before or {"checklist": None, "kind": "spending"}
    text, said = _without_checklist(re.sub(r"^(?:call it|name it|it'?s)\s+", "", answer, flags=re.IGNORECASE))
    name = _name(text)

    if not name or is_talk(name):
        return None

    if said is not None:
        wanted = {**wanted, "checklist": said, "kind": "spending"}
    elif wanted.get("checklist") is not True and _names_a_workout(name, history[-2]["content"] if len(history) > 1 else ""):
        # "create a list", then "Gym": a workout list, as when the name came in the first message
        wanted = {**wanted, "checklist": False, "kind": "workout"}

    return _next(user_id, {**wanted, "name": name})
