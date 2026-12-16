import re

UNLIMITED = -1

_ANY_NUMBER = re.compile(r"A deck can have any number of cards named", re.IGNORECASE)
_UP_TO = re.compile(r"A deck can have up to (\w+) cards named", re.IGNORECASE)
_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
}


def deck_limit(oracle_text: str) -> int | None:
    """R14: None é o singleton normal; UNLIMITED para "any number"; N para "up to N"."""
    if _ANY_NUMBER.search(oracle_text):
        return UNLIMITED
    match = _UP_TO.search(oracle_text)
    if match is None:
        return None
    word = match[1].lower()
    if word.isdigit():
        return int(word)
    if word in _NUMBER_WORDS:
        return _NUMBER_WORDS[word]
    raise ValueError(f"limite de cópias não reconhecido: {match[0]!r}")
