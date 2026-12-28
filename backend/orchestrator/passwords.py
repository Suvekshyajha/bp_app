"""Refuses the passwords that are tried first when guessing, and those known from leaks of other websites.

Leaks are looked up at Have I Been Pwned (`PWNED_CHECK=false` turns it off). Only the first 5 characters of the
password's SHA-1 are sent; the answer lists every leaked hash that starts with them and is compared here, so the
service cannot tell which password was asked about.
"""

import hashlib
import logging
import os

import httpx

from common import resilience

logger = logging.getLogger(__name__)

RANGE_URL = "https://api.pwnedpasswords.com/range/"
TIMEOUT_SECONDS = 2.0

_transport: httpx.BaseTransport | None = None  # tests put a stand-in here

# httpx writes every address it asks at INFO, and this one holds a part of the password's hash
logging.getLogger("httpx").setLevel(logging.WARNING)

# Compared in lower case, with any trailing digits and punctuation also removed
_COMMON_WORDS = {
    "password", "passw0rd", "p@ssword", "p@ssw0rd", "qwerty", "qwertyuiop",
    "admin", "welcome", "letmein", "iloveyou", "abc", "abcd", "abcdef",
    "monkey", "dragon", "sunshine", "princess", "football", "baseball",
    "changeme", "change_me", "secret", "nepal", "kathmandu",
}

_COMMON = {
    "12345678", "123456789", "1234567890", "123123123", "11223344",
    "1q2w3e4r", "1qaz2wsx", "qwerty123", "asdfghjkl", "zxcvbnm123",
    "abcd1234", "abc12345", "a1b2c3d4",
}

_SEQUENCES = ("01234567890123456789", "abcdefghijklmnopqrstuvwxyz")


def is_common(password: str) -> bool:
    lowered = password.lower()

    if lowered in _COMMON or len(set(lowered)) < 3:
        return True

    if any(lowered in s or lowered in s[::-1] for s in _SEQUENCES):
        return True

    word = lowered.rstrip("0123456789!@#$.?_-")
    return word in _COMMON_WORDS


def is_leaked(password: str) -> bool:
    """True if the password is in a known leak. False when the service gives no usable answer: it must not be
    able to stop people from choosing a password."""

    if os.getenv("PWNED_CHECK", "true").strip().lower() == "false":
        return False

    digest = hashlib.sha1(password.encode("utf-8"), usedforsecurity=False).hexdigest().upper()

    try:
        with resilience.provider("pwned").call_sync("range") as call:
            with httpx.Client(timeout=TIMEOUT_SECONDS, transport=_transport) as client:
                # Padding: the size of the encrypted answer does not show which 5 characters were asked
                reply = client.get(RANGE_URL + digest[:5], headers={"Add-Padding": "true"})

            call.status(reply.status_code)

        if reply.status_code != 200:
            return False

        for line in reply.text.splitlines():
            suffix, _, count = line.partition(":")

            if suffix.strip().upper() == digest[5:]:
                return int(count) > 0  # a padding row has the count 0
    except Exception as error:  # the kind only: its text can hold the address
        logger.warning("Leaked-password check skipped: %s", type(error).__name__)

    return False
