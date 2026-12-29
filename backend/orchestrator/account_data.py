"""Every table of every service that holds something of a user, and what the download of their data does with it.

One list on purpose: tests/test_account_data.py reads the models of all four services and fails when a table is
missing here, so a new table cannot be forgotten.
"""

# service -> table -> the file of the download it goes into, or, after "-", why it is left out
TABLES = {
    "orchestrator": {
        "users": "account.json",
        "sessions": "account.json",  # as the signed-in devices; the session ids are secrets
        "session_details": "account.json",
        "security_events": "account.json",
        "admin_users": "account.json",
        "quality_reviews": "account.json",
        "email_checks": "account.json",  # whether the address is confirmed
        "account_deletions": "- an account that is being deleted cannot log in to ask for it",
        "blocked_users": "- a blocked account cannot log in to ask for it",
        "password_resets": "- must choose a new password first, which removes the row",
        "password_reset_tokens": "- a secret, and it lives for minutes",
        "invites": "- addresses of other people, waiting for an account; only an administrator has any",
        "known_devices": "- a hash of a device cookie; the devices themselves are in account.json",
    },
    "retriever": {
        "conversations": "chats/",
        "messages": "chats/",
        "facts": "facts.json",
        "fact_sources": "facts.json",
        "fact_proposals": "facts.json",
        "graph_threads": "- the paused state of a waiting proposal, which is in facts.json",
    },
    "ingestion": {"documents": "documents.json"},
    "records": {
        "spaces": "spaces.json",
        "journal_entries": "journal_entries.json",
        "tracker_lists": "tracker_lists.json",
        "tracker_records": "tracker_records.json",
        "unit_rates": "unit_rates.json",
        "recurring": "recurring.json",
        "reminders": "reminders.json",
        "study_cards": "study_cards.json",
        "study_ratings": "study_ratings.json",
    },
}
