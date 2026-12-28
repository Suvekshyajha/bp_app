"""Answers about using InfoMate itself, written by us and the same for everyone.

This is the only text that is ever put into Redis for the chat (help_cache.py): nothing a user wrote, no answer of
a model. Write what the app really shows, name no limit that a setting can change, and give every entry two or
three ways to ask for it. After a change run `python help_cache.py` once (run-all.ps1 does it).
"""

import re
from typing import NamedTuple


class Entry(NamedTuple):
    questions: tuple[str, ...]
    answer: str


ENTRIES: dict[str, Entry] = {
    "upload": Entry(
        ("How do I upload a document?", "How can I add a file to my library?", "Where do I upload a PDF?"),
        "Open **Library** and choose your file, or use the attach button next to the message box. Wait until it shows **Ready**, "
        "then tick it and ask your question.",
    ),
    "file_types": Entry(
        ("What file types can I upload?", "Can I upload a picture?", "What is the largest document I can upload?"),
        "You can upload PDF, Word (.docx), text (.txt), Markdown (.md) and pictures (PNG, JPG, WebP). The largest size for each "
        "kind is shown on the **Library** page.",
    ),
    "ask_documents": Entry(
        ("How do I ask questions about my documents?", "How can I use a document in chat?"),
        "Tick up to 5 documents that show **Ready**, then ask. The ticks count for that one question. With nothing ticked, all "
        "your ready documents are searched. The parts that were used are listed under **Sources** below the answer.",
    ),
    "delete_document": Entry(
        ("How do I delete a document?", "How can I remove a file from my library?"),
        "Open **Library**, find the document and choose delete. Its text is removed from the search too, and so are the "
        "flashcards made from it. This cannot be undone.",
    ),
    "delete_chat": Entry(
        ("How do I delete a chat?", "How can I remove a conversation?"),
        "Use **Delete conversation** next to the chat in the sidebar. Its messages are erased and no longer used in other chats. "
        "Records and journal entries you saved from it stay.",
    ),
    "forget": Entry(
        ("How do I make you forget a message?", "How can I stop a message from being used in other chats?"),
        "Press **Forget** under your question, or send \"forget this\" for the last one. The AI then no longer uses that question "
        "or its reply in any chat. **Remember** undoes it.",
    ),
    "memory": Entry(
        ("Where can I see what the AI remembers?", "What does the app remember about me?", "Where do I find my saved facts?"),
        "Choose **What the AI remembers** in the chat sidebar. It lists your questions from all chats, and its **Facts** tab the "
        "facts you approved. You can add, change or delete facts there.",
    ),
    "facts": Entry(
        ("How are facts about me saved?", "Does the app save facts without asking me?"),
        "Never without asking. After an answer you may see **Remember this about you?** with the facts found in your message. "
        "Untick, change or reject them: nothing is saved until you agree.",
    ),
    "privacy": Entry(
        ("Is my data encrypted?", "Who can read my chats?", "Is my data private in this app?", "How is my chat data stored?"),
        "Your messages, documents, journal and records are encrypted where they are stored, and searches only ever look at your "
        "own data. To write a reply, your message and what it needs are sent to outside AI services (Groq and Google), so do not "
        "write anything they must not receive.",
    ),
    "web_search": Entry(
        ("How do I turn on web search?", "Can you search the web in this chat?"),
        "Use the **Web search** switch at the message box. It is off until you turn it on. Answers then show numbered links to "
        "the pages they used.",
    ),
    "tracker_add": Entry(
        ("How do I log an expense?", "How can I add something to the tracker?", "How do I track my spending?"),
        "Type it in chat, for example \"Spent 450 on lunch\". You see exactly what will be saved, and nothing is saved until you "
        "approve it. You can also add it by hand on the **Tracker** page.",
    ),
    "tracker_edit": Entry(
        ("How do I change a record in the tracker?", "How can I delete an expense?"),
        "On the **Tracker** page, open the list and edit or delete the record. In chat you can also say \"change my lunch to 500\" "
        "and approve the change.",
    ),
    "new_list": Entry(
        ("How do I make a new list?", "How can I create a checklist?", "Can I have several lists in the tracker?"),
        "On the **Tracker** page choose **New list**, or say \"add a new list\" in chat. A list for spending can also be a "
        "checklist, whose items you tick off.",
    ),
    "budget": Entry(
        ("How do I set a budget for a list?", "Can I have a budget in the tracker?"),
        "Say it in chat with the name of the list, for example \"my Groceries budget is 5000\". What is spent and what is left is "
        "then worked out from the records in that list.",
    ),
    "journal_add": Entry(
        ("How do I write a journal entry?", "How can I add to my journal?"),
        "Open **Journal** and choose **New entry**, then **Save entry**. In chat you can also ask to save something to your "
        "journal and approve it.",
    ),
    "journal_ask": Entry(
        ("Can I ask questions about my journal?", "How do I search my journal in chat?"),
        "Yes. Ask in chat, for example \"What is in my journal about work?\". The answer uses only your journal entries and lists "
        "the ones it used.",
    ),
    "journal_export": Entry(
        ("Can I export my journal?", "How do I download my journal?"),
        "Yes. The export links are on the **Journal** page, with your entries.",
    ),
    "study": Entry(
        ("How do I make flashcards?", "What can I do on the study page?", "How can I make a quiz from my notes?"),
        "Open **Study** and tick up to 5 ready documents. You can then ask about them, or make flashcards, a quiz or a study "
        "guide from them.",
    ),
    "flashcard_review": Entry(
        ("How do flashcard reviews work?", "When does a flashcard come back?"),
        "Turn the card and grade yourself **Again**, **Good** or **Easy**. The better you knew it, the later it comes back. "
        "**All cards** on the **Study** page shows when each one is due.",
    ),
    "spaces": Entry(
        ("What is a space?", "How do I create a space?", "How can I group my chats and documents?"),
        "A space groups chats, documents, lists and journal entries under one name, such as \"Semester exams\". Use the **Space** "
        "menu in the sidebar to make one. A chat in a space searches only that space.",
    ),
    "delete_space": Entry(
        ("What happens when I delete a space?", "How do I delete a space?"),
        "Open **Manage spaces** in the **Space** menu and delete it there. Nothing in it is deleted: its chats, documents, lists "
        "and entries are then simply in no space.",
    ),
    "insights": Entry(
        ("What is the insights page?", "Where can I see my spending for the month?"),
        "**Insights** shows one month at a glance: what you spent, trained and wrote, and your mood. Choose a day in its calendar "
        "to see everything you saved on it.",
    ),
    "password": Entry(
        ("How do I change my password?", "Where can I change my password?", "How do I reset my password?"),
        "Open **Account settings** and use **Change password**. If you no longer know it, choose **Forgot your password?** on the "
        "login page.",
    ),
    "devices": Entry(
        ("Where can I see my signed-in devices?", "How do I log out of my other devices?"),
        "Open **Account settings**. It lists the devices that are signed in, and you can log out one of them or all the others.",
    ),
    "dark_mode": Entry(
        ("How do I turn on dark mode?", "Can I use the app in light mode?"),
        "Use the sun or moon button at the top of the page. Your choice is remembered in this browser.",
    ),
    "regenerate": Entry(
        ("How do I regenerate an answer in this chat?", "Can I edit a message I already sent?"),
        "Use **Regenerate response** under the answer, or **Edit message** on your own question. Everything after that point in "
        "the chat is replaced.",
    ),
}

# The message must be a question about using something ...
_ASKS = re.compile(
    r"^\W*(?:please\s+|hey\s+|hi\s+)?(?:how\s+(?:do|does|can|could|to|are|is)\b|where\s+(?:do|can|is|are)\b|when\s+does\b|can\s+(?:i|you)\b|"
    r"what\s+(?:is|are|does|can|happens|file|kind|kinds)\b|who\s+can\b|(?:is|are)\s+(?:my|the|it|there)\b|does\s+(?:the|this|it)\b)",
    re.IGNORECASE,
)
# ... and name a part of the app
_APP = re.compile(
    r"\b(?:infomate|info mate|app|upload(?:s|ing)?|documents?|files?|pdf|library|chats?|conversations?|messages?|remembers?|facts?|web|trackers?|"
    r"expenses?|spending|records?|lists?|checklists?|budgets?|journal|flashcards?|quiz|study|spaces?|insights|password|devices?|"
    r"dark mode|light mode|data)\b",
    re.IGNORECASE,
)
# Someone who writes about a loss or their health is never handed a help text
_PERSONAL = re.compile(
    r"\b(?:die[ds]?|dying|death|dead|passed away|funeral|suicid\w*|kill\w*|hurt\w*|abus\w*|depress\w*|anxi\w*|afraid|scared|sad|lonely|"
    r"cry\w*|griev\w*|grief|cancer|diagnos\w*|pregnan\w*)\b",
    re.IGNORECASE,
)
MAX_CHARS = 120


def may_ask(message: str) -> bool:
    """Whether a message is a short how-to question about the app. Only these are compared with the entries. One
    with a number or an address in it is about the user's own things."""

    return (
        len(message) <= MAX_CHARS and not re.search(r"[\d@]", message)
        and bool(_ASKS.search(message)) and bool(_APP.search(message)) and not _PERSONAL.search(message)
    )
