"""Reading "remind me to call the bank tomorrow at 5 pm", by code: no model call.

What the message leaves out is asked for, never guessed: a day, a time, and whether "at 5" is morning or evening.
Nothing is saved here. The user sees the reminder on a card first (turn/approval.py saves it).
"""

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

MAX_CHARS = 300
MAX_TEXT_CHARS = 200
MAX_AHEAD_DAYS = 5 * 365

WHEN = "When should I remind you? Please give a day and a time, for example: tomorrow at 5 pm."
WHICH_DAY = "Which day should I remind you? For example: tomorrow, Friday or 5 January."
WHAT_TIME = "What time should I remind you? For example: 5 pm or 17:00."
MORNING_OR_EVENING = "Is that in the morning or in the evening? Please reply am or pm."
PASSED = "That time has already passed. When should I remind you instead? Please give a day and a time."
_QUESTIONS = (WHEN, WHICH_DAY, WHAT_TIME, MORNING_OR_EVENING, PASSED)

LIMITS = (
    "A reminder can go off once, every day, every week on one day, or every month on one date, at one time, until you "
    'delete it. Please ask again that way, for example: "remind me every Monday at 9 am to send the report".'
)
HOW = 'Tell me in one message what to remind you of and when, for example: "remind me to call the bank tomorrow at 5 pm".'
WHERE = "You can see, change and delete your reminders in the Reminders section of the Tracker page. The bell at the top shows those that are due."
CARD = "Please check this reminder. I will set it once you save it."
CANCELLED = "Okay, I did not set a reminder."

_POLITE = r"^(?:(?:hey|hi|ok|okay|please|kindly|can you|could you|will you|would you|i want you to|i need you to)[\s,]+)*"
_LEAD = re.compile(
    _POLITE + r"(?:remind me|(?:set|add|create|make)(?: up)?(?: me)? (?:a |an |another )?(?:new )?"
    r"(?:(?P<early>daily|weekly|monthly) )?reminders?(?: for me)?)\b(?! (?:e-?mails?|mails?|letters?|apps?|posters?|templates?|systems?|features?|services?"
    r"|(?:messages?|texts?|notes?|cards?) (?:for|to|that|about))\b)[\s,:]*(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
# "remind me what I said about tea" asks for something: that is ordinary chat
_RECALL = re.compile(
    r"^(?:(?:please|again)[\s,]+)*(?:again\W*$|(?:(?:of|about|to tell me)\s+)?(?:what|how|why|who|whom|whose|when|where|which|if|whether)\b"
    r"|(?:did|does|is|are|was|were|am|(?:do|have|has|had|should|can|could|will|would) (?:i|you|we|they|he|she|it|my|the))\b)",
    re.IGNORECASE,
)
# "remind me the capital of France", "remind me about our project": a reminder only if it also says when
_ABOUT = re.compile(r"^(?:please[\s,]+)?(?:of|about|that|the|my|our|your|his|her|their|a|an|this|these|those)\b", re.IGNORECASE)
_MANAGE = re.compile(
    _POLITE + r"(?:show|list|see|open|what are|delete|cancel|remove|change|edit|stop)\s+(?:me\s+)?(?:all\s+)?(?:of\s+)?"
    r"(?:my|the|a|this|that)?\s*reminders?(?:\s+(?:about|to|for|at|on)\b.*)?[\s.?!]*$",
    re.IGNORECASE,
)
_CANCEL = re.compile(r"^(?:no|nope|cancel|stop|never ?mind|forget it|don'?t|no thanks)[\s.!]*$", re.IGNORECASE)

_MONTH = r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_NAMES = "|".join(_DAYS)
_SHORT = r"mon|tues?|wed|thu(?:rs?)?|fri|sat|sun"
_TOMORROW = r"tom+or+ow|tmrw|tmr"
_COUNTS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10, "half an": 0.5}
_COUNT = r"\d{1,4}|half an|an?|one|two|three|four|five|six|seven|ten"
_END = r"(?![\w'’/-])"  # "Monday's report" is what the reminder is about, not its day

_AFTER = re.compile(
    rf"\bin (?P<count>{_COUNT}) (?P<unit>minutes?|mins?|hours?|hrs?)"
    rf"(?:(?P<half> and a half)| (?:and )?(?P<more>\d{{1,2}}) (?:minutes?|mins?))?{_END}", re.IGNORECASE,
)
# "march 5 km" and "may 15 people" are no days
_UNIT = r"(?! ?(?:kms?|kilomet\w*|miles?|m|met(?:er|re)s?|steps|minutes?|mins?|hours?|times|laps|people|persons|kgs?|days|weeks|months)\b)"
_DAY = re.compile(
    r"\b(?:on |from |starting )?(?:"
    r"(?P<iso>\d{4}-\d{2}-\d{2})"
    rf"|(?P<d1>\d{{1,2}})(?:st|nd|rd|th)? (?:of )?(?P<m1>{_MONTH})(?:,? (?P<y1>\d{{4}}))?"
    rf"|(?P<m2>{_MONTH}) (?P<d2>\d{{1,2}})(?:st|nd|rd|th)?(?:,? (?P<y2>\d{{4}}))?(?!\d){_UNIT}"
    rf"|(?P<near>(?:the )?day after (?:{_TOMORROW})|today|{_TOMORROW}|tonight|this (?:morning|afternoon|evening))"
    rf"|(?:this |next |coming )?(?P<name>{_NAMES})"
    rf"|(?<!the )(?P<short>{_SHORT})(?= (?:at|by|around|\d|morning|afternoon|evening|night|noon)\b|\W*$)"
    rf"|(?:in )(?P<count>{_COUNT}) (?P<unit>days?|weeks?)"
    r"|the (?P<nth>\d{1,2})(?:st|nd|rd|th)"
    rf"){_END}",
    re.IGNORECASE,
)
_SLASHED = re.compile(r"\b\d{1,2}[/.]\d{1,2}(?:[/.]\d{2,4})?\b")  # 5/1 is two different days: ask
# "a daily planner", "my weekly review": the word alone is a rule only where nothing follows that it could describe
_ALONE = r"(?<!\ba )(?<!\bthe )(?<!\bmy )(?<!\bour )(?<!\byour )"
_RULE = r"(?=\W*$|\s*[.,!?]|\s+(?:at|on|from|to|starting|in|about|that|please|by|around|until|till|for|\d+)\b)"
_REPEAT = re.compile(
    rf"\b(?:(?P<daily>every ?day|{_ALONE}daily{_RULE}|each day|every (?P<part>morning|afternoon|evening|night))"
    rf"|(?:every|each) (?:week on )?(?P<name>{_NAMES}|{_SHORT})s?|on (?P<plural>{_NAMES})s"
    rf"|(?P<weekly>every week|{_ALONE}weekly{_RULE}|each week)|(?P<monthly>every month|{_ALONE}monthly{_RULE}|each month)){_END}",
    re.IGNORECASE,
)
# Repeats there are not: said, instead of setting something else
_OTHER_REPEAT = re.compile(
    rf"\b(?:every|each) (?:other|second|third|few|couple|\d+\w*|{_COUNT}|week ?days?|weekends?|(?:working|business) days?"
    r"|half|hours?|minutes?|years?|quarters?|fortnight)\b"
    r"|\b(?:once|twice|\w+ times) (?:a|per|each|every) (?:hour|day|week|month|year)\b"
    rf"|\b(?:every|each) (?:{_NAMES}|{_SHORT})s?\s*(?:,|&|and|or)\s*(?:every |on )?(?:{_NAMES}|{_SHORT})s?\b"
    rf"|\bon (?:{_NAMES})s\s*(?:,|&|and|or)\s*(?:on )?(?:{_NAMES})s\b",
    re.IGNORECASE,
)
_UNTIL = re.compile(rf"\b(?:until|till|for) (?:the |next )?(?:\d|{_NAMES}|{_MONTH}|{_TOMORROW}|end of|(?:{_COUNT}) (?:days?|weeks?|months?|years?))", re.IGNORECASE)
# A time that is not one yet: "next month", "in 2 months", "10 minutes before my 5 pm meeting"
_VAGUE = re.compile(rf"\b(?:next (?:week|month|year)|(?:this|the|next) weekend|in (?:{_COUNT}|a few|a couple of) (?:months?|years?))\b", re.IGNORECASE)
_RELATIVE = re.compile(
    rf"\b(?:(?:{_COUNT}) (?:minutes?|mins?|hours?|hrs?|days?|weeks?|months?)|the (?:day|night|evening|morning|week)) (?:before|after|prior to|ahead of)\b"
    rf"(?! (?:{_TOMORROW})\b)", re.IGNORECASE,
)
_JOINED = re.compile(r"\s*(?:and|or|&|to|-|until|till|then)\s*", re.IGNORECASE)
_HALF = r"(?P<half>a\.?m\b\.?|p\.?m\b\.?)"
_TIME = re.compile(
    rf"\b(?:(?:at|by|around) )?(?:(?P<h1>\d{{1,2}})(?:[:.](?P<m1>\d{{2}}))? ?{_HALF}"
    rf"|(?P<h2>\d{{1,2}}):(?P<m2>\d{{2}}){_END}"
    rf"|(?P<word>noon|midday|midnight){_END})"
    rf"|\bat (?P<h3>\d{{1,2}})(?: o'?clock)?{_END}(?! (?:{_MONTH})\b)",
    re.IGNORECASE,
)
_PART = re.compile(rf"\b(?:in the |at )?(?P<part>morning|afternoon|evening|night){_END}", re.IGNORECASE)
_PM = ("afternoon", "evening", "night", "tonight")
_NIGHT = ("night", "tonight")
_WORD_NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
_SPOKEN = re.compile(rf"\b(?P<by>half past|quarter past|quarter to) (?P<hour>\d{{1,2}}|{'|'.join(_WORD_NUMBERS)})\b(?!:)", re.IGNORECASE)
_BARE_HOUR = re.compile(rf"\W*(?P<hour>\d{{1,2}})(?=\W*$|\s+(?:in the|at|today|tonight|{_TOMORROW}|morning|afternoon|evening|night|o'?clock)\b)", re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+")
_FILLERS = set((
    "a about actually around at be by do fine for good from great hmm how i instead is it let lets make maybe me month my next no of ok "
    "okay on or please remind s say set sorry sure thank thanks that the then think this to want week weekend will with would year yeah yes you"
).split())


def _local(zone: str, now: datetime | None) -> datetime:
    now = now or datetime.now(timezone.utc)

    try:
        return now.astimezone(ZoneInfo(zone))
    except Exception:  # unknown: the records service would refuse it too
        return now.astimezone(timezone.utc)


def _on(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _next_nth(day: int, today: date) -> date | None:
    """The next month (this one first) that has this day."""

    for ahead in range(4):
        month = today.month - 1 + ahead
        found = _on(today.year + month // 12, month % 12 + 1, day)

        if found and found >= today:
            return found

    return None


def _weekday(name: str) -> int:
    return next(place for place, day in enumerate(_DAYS) if day.startswith(name[:3].lower()))


def _day(found: re.Match, today: date) -> date | None:
    if found["iso"]:
        return _on(*map(int, found["iso"].split("-")))

    if month := found["m1"] or found["m2"]:
        number, day = _MONTHS.index(month[:3].lower()) + 1, int(found["d1"] or found["d2"])

        if year := found["y1"] or found["y2"]:
            return _on(int(year), number, day)

        # The next one: "5 January" said in December is in the new year
        days = [_on(year, number, day) for year in range(today.year, today.year + 5)]
        return next((one for one in days if one and one >= today), None)

    if near := (found["near"] or "").lower():
        return today + timedelta(days=2 if "after" in near else 1 if near.startswith(("tom", "tm")) else 0)

    if name := found["name"] or found["short"]:
        ahead = (_weekday(name) - today.weekday()) % 7
        return today + timedelta(days=ahead or (7 if "next" in found[0].lower() else 0))

    if found["nth"]:
        return _next_nth(int(found["nth"]), today)

    count = found["count"].lower()
    count = int(count) if count.isdigit() else int(_COUNTS[count])
    return today + timedelta(days=count * (7 if found["unit"].lower().startswith("week") else 1))


def _clock(found: re.Match, pm: bool | None, night: bool = False) -> tuple[int, int] | str | None:
    """(hour, minute); "half" when it could be morning or evening; None for no real time."""

    if word := found["word"]:
        return (0, 0) if word.lower() == "midnight" else (12, 0)

    hour, minute = int(found["h1"] or found["h2"] or found["h3"]), int(found["m1"] or found["m2"] or 0)

    if minute > 59 or hour > 23:
        return None

    if found["half"]:
        pm = found["half"].lower().startswith("p")

        if not 1 <= hour <= 12:
            return None
    elif hour > 12 or hour == 0 or (found["h2"] or "").startswith("0"):
        return hour, minute
    elif pm is None:
        return "half"
    elif night and (hour < 5 or hour == 12):  # "tonight at 12", "at 2 in the night"
        pm = False

    return hour % 12 + (12 if pm else 0), minute


def _pick(pattern: re.Pattern, text: str) -> re.Match | None:
    """The one that says when: right after "remind me", else the last ("the 5 January bill tomorrow")."""

    found = list(pattern.finditer(text))

    return None if not found else found[0] if found[0].start() == 0 else found[-1]


def _spoken(text: str) -> str:
    """"half past 5" as "5:30", which the patterns read."""

    def digits(found: re.Match) -> str:
        said, by = found["hour"].lower(), found["by"].lower()
        hour = int(said) if said.isdigit() else _WORD_NUMBERS.index(said) + 1

        return f"{hour}:30" if by.startswith("half") else f"{hour}:15" if by.endswith("past") else f"{(hour - 1) or 12}:45"

    return _SPOKEN.sub(digits, text)


def _joined(pattern: re.Pattern, text: str) -> bool:
    """Two of them side by side: "at 9 am and 9 pm", "from 5 pm to 6 pm"."""

    found = list(pattern.finditer(text))

    return any(_JOINED.fullmatch(text[one.end():two.start()]) for one, two in zip(found, found[1:]))


def _is_answer(left: str, request: str) -> bool:
    """Whether what is left of an answer, without its day and time, says nothing else. "I paid 500 for lunch at
    1 pm" is about something else, though it holds a time."""

    known = _FILLERS | {word.lower() for word in _WORD.findall(request)}

    return all(word.lower() in known for word in _WORD.findall(left))


def _tidy(text: str) -> str:
    text = " ".join(text.split()).strip(" ,.;:-!?")
    text = re.sub(r"^(?:(?:to|that|about|of|for)\s+)+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"(?:\s+(?:please|at|on|by|from))+$", "", text, flags=re.IGNORECASE).strip(" ,.;:-!?")

    return text[:1].upper() + text[1:MAX_TEXT_CHARS]


def _cut(text: str, *found: re.Match | None) -> str:
    """The text without the words that said when."""

    for start, end in sorted((one.span() for one in found if one), reverse=True):
        text = text[:start] + " " + text[end:]

    return text


def _read(rest: str, early: str, answers: list[str], zone: str, now: datetime) -> dict:
    today = now.date()
    said = {"day": None, "clock": None, "repeat": "none", "every": None}
    rest, answers = _spoken(rest), [_spoken(one) for one in answers]
    text = rest
    half = None
    night = relative = False

    # The request first, then the answers to our questions, which win over it
    for position, part in enumerate([rest, *answers]):
        if position and (bare := _BARE_HOUR.match(part)):
            part = "at " + part[bare.start("hour"):]  # just "5", or "9 in the morning", after "What time?"

        repeat, after = _pick(_REPEAT, part), _pick(_AFTER, part)
        free = _cut_same(part, repeat, after)
        time = _pick(_TIME, free)
        free = _cut_same(free, time)
        day = _pick(_DAY, free)
        same_day = _joined(_DAY, free)
        free = _cut_same(free, day)

        if (
            _OTHER_REPEAT.search(part) or (repeat and _UNTIL.search(part)) or same_day
            or _joined(_TIME, _cut_same(part, repeat, after))
        ):
            return {"text": "", "timed": True, "ask": LIMITS}

        word = _pick(_PART, free) if (time or answers) else None
        named = [w for w in ((day or {"near": None})["near"], word and word["part"], repeat and repeat["part"]) if w]

        if named:
            night = any(w.lower().split()[-1] in _NIGHT for w in named)
            half = any(w.lower().split()[-1] in _PM for w in named) if any(
                w.lower().split()[-1] in (*_PM, "morning") for w in named) else half

        if position and re.fullmatch(r"\W*(?:in the )?(a\.?m\.?|p\.?m\.?|morning|evening|afternoon|night)\W*", part, re.IGNORECASE):
            half = not re.search(r"a\.?m|morning", part, re.IGNORECASE)
            night = "night" in part.lower()
        elif position and not _is_answer(_cut(part, *_apart(repeat, after, time, day, word)), rest):
            return {"said_nothing": True}

        if repeat:
            said["repeat"] = "daily" if repeat["daily"] else "monthly" if repeat["monthly"] else "weekly"
            said["every"] = repeat["name"] or repeat["plural"]

        if after:
            count = after["count"].lower()
            count = float(count) if count.isdigit() else _COUNTS[count]
            count += 0.5 if after["half"] else 0
            seconds = count * (3600 if after["unit"].lower().startswith("h") else 60) + int(after["more"] or 0) * 60
            # As a moment, so that a change of the clocks in between does not move it; whole minutes, never early
            then = (now.astimezone(timezone.utc) + timedelta(seconds=seconds + 59)).astimezone(now.tzinfo)
            said["day"], said["clock"] = then.date(), (then.hour, then.minute)

        if time:
            said["clock"] = time

        if day:
            said["day"] = _day(day, today) or "wrong"
        elif _SLASHED.search(_cut(free, time)):
            said["day"] = "wrong"

        if _VAGUE.search(part) and not (day and (day["iso"] or day["m1"] or day["m2"] or day["near"])):
            said["day"] = "wrong"

        if _RELATIVE.search(part):  # before what is not always clear, so the moment itself is asked for
            said["day"] = said["clock"] = None
            relative = True
        elif position:
            relative = False

        if position == 0 and relative:
            text = _cut(part, repeat)
        elif position == 0:
            text = _cut(part, *(one for one in (repeat, after, time, day, word) if one))
        elif not any((repeat, after, time, day, _VAGUE.search(part), _RELATIVE.search(part))) and half is None:
            return {"said_nothing": True}

    if early:
        said["repeat"] = early.lower()

    text = _tidy(text)
    every, day, clock = said["every"], said["day"], said["clock"]
    timed = said["day"] is not None or clock is not None or said["repeat"] != "none"

    if isinstance(clock, re.Match):
        clock = _clock(clock, half, night)

    if not text:
        return {"text": "", "timed": timed}

    if relative:
        return {"text": text, "timed": True, "ask": WHAT_TIME if said["repeat"] != "none" else WHEN}

    if day == "wrong":
        return {"text": text, "timed": timed, "ask": WHICH_DAY}

    if day is None and every:
        day = today + timedelta(days=(_weekday(every) - today.weekday()) % 7)

    if clock is None:
        # "every month" with no day starts today, "every day" too: only the time is missing
        return {"text": text, "timed": timed, "ask": WHAT_TIME if day or said["repeat"] != "none" else WHEN}

    if clock == "half":
        return {"text": text, "timed": timed, "ask": MORNING_OR_EVENING}

    # The small hours of "tonight" and "Friday night" belong to the next day; so does the midnight of "today"
    if isinstance(day, date) and said["repeat"] == "none" and clock[0] < 5 and (night or (clock == (0, 0) and day == today)):
        day += timedelta(days=1)

    ahead = clock > (now.hour, now.minute)

    if day is None:
        # A time alone is the next one there is; so is the first day of a repeat with none named
        day = today + timedelta(days=0 if ahead or said["repeat"] in ("weekly", "monthly") else 1)
    elif day == today and not ahead and said["repeat"] == "none":
        # "on Monday" said on a Monday after that time means the next one
        if _names_weekday(rest, answers):
            day += timedelta(days=7)
        else:
            return {"text": text, "timed": True, "ask": PASSED}

    if day < today:
        return {"text": text, "timed": True, "ask": PASSED}

    if (day - today).days > MAX_AHEAD_DAYS:
        return {"text": text, "timed": True, "ask": WHICH_DAY}

    return {"change": {
        "kind": "reminder", "op": "add", "text": text, "date": day.isoformat(), "time": "%02d:%02d" % clock,
        "repeat": said["repeat"], "zone": zone,
    }}


def _apart(*found: re.Match | None) -> list[re.Match]:
    return [one for one in found if one]


def _cut_same(text: str, *found: re.Match | None) -> str:
    """Blanked out, not removed, so places in it are still places in the message."""

    for one in found:
        if one:
            text = text[: one.start()] + "\0" * (one.end() - one.start()) + text[one.end():]

    return text


def _names_weekday(rest: str, answers: list[str]) -> bool:
    found = next((one for part in reversed([rest, *answers]) if (one := _pick(_DAY, part))), None)

    return bool(found and (found["name"] or found["short"]))


def asked(history: list[dict]) -> bool:
    return bool(history) and history[-1]["role"] == "assistant" and history[-1]["content"] in _QUESTIONS


def _request(history: list[dict]) -> tuple[str, list[str]]:
    """The message that asked for the reminder, and the answers given since."""

    answers: list[str] = []

    for place in range(len(history) - 1, 0, -2):
        if history[place]["content"] not in _QUESTIONS or history[place - 1]["role"] != "user":
            break

        if _LEAD.match(history[place - 1]["content"].strip()):
            # After "that time has passed" the old day and time no longer count
            return history[place - 1]["content"].strip(), answers

        answers.insert(0, history[place - 1]["content"].strip())

    return "", []


def concerns(message: str, history: list[dict]) -> bool:
    text = message.strip()

    return len(text) <= MAX_CHARS and (bool(_LEAD.match(text) or _MANAGE.match(text)) or asked(history))


def read(message: str, history: list[dict], zone: str, now: datetime | None = None) -> dict | None:
    """{"say": text}, {"change": what the card shows}, or None: not about a reminder, so ordinary chat."""

    message = message.strip()

    if not concerns(message, history):
        return None

    zone = zone or "UTC"
    local = _local(zone, now)
    answers: list[str] = []

    if not (found := _LEAD.match(message)):
        if _MANAGE.match(message):
            return {"say": WHERE}

        if _CANCEL.match(message):
            return {"say": CANCELLED}

        first, answers = _request(history)
        found = _LEAD.match(first)

        if not found:
            return None

        answers.append(message)

    rest = found["rest"].strip()

    if _RECALL.match(rest):
        return None

    got = _read(rest, found["early"] or "", answers, zone, local)

    if got.get("said_nothing"):
        return None  # the answer is about something else: the chat goes on

    if "change" in got:
        return got

    if got.get("ask") == LIMITS:
        return {"say": LIMITS}

    if not got["text"]:
        return {"say": HOW}

    if _ABOUT.match(rest) and not got["timed"]:
        return None  # "remind me about our project"

    return {"say": got["ask"]}
