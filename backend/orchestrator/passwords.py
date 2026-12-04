"""Refuses the passwords that are tried first when guessing."""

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
