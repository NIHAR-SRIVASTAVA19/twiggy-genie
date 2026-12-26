"""The few readings of a user message that must be decided by code rather than by the model."""

import re
from typing import Literal

from app.domain.policy import normalise_allergens

_YES = frozenset(
    [
        "yes",
        "yeah",
        "yep",
        "yup",
        "yess",
        "ok",
        "okay",
        "sure",
        "confirm",
        "confirmed",
        "proceed",
        "haan",
        "han",
        "haanji",
        "ji",
        "bilkul",
        "theek",
        "thik",
        "हाँ",
        "हां",
        "हा",
        "जी",
        "ठीक",
        "बिल्कुल",
        "ओके",
    ]
)
_YES_PHRASES = (
    "go ahead",
    "place it",
    "place the order",
    "place order",
    "order it",
    "do it",
    "kar do",
    "कर दो",
)
# Words that may surround a yes without changing its meaning.
_NEUTRAL = frozenset(
    [
        "please",
        "pls",
        "go",
        "ahead",
        "place",
        "it",
        "the",
        "order",
        "do",
        "that",
        "this",
        "my",
        "now",
        "thanks",
        "thank",
        "you",
        "kar",
        "karo",
        "do",
        "de",
        "dijiye",
        "hai",
        "genie",
        "looks",
        "good",
        "great",
        "perfect",
        "fine",
        "am",
        "i",
        "sure",
        "absolutely",
        "definitely",
        "कर",
        "दो",
        "करो",
        "है",
        "ऑर्डर",
    ]
)


def is_plain_yes(message: str) -> bool:
    """True only for an unqualified yes. "Yes but make it two" is an edit, so it returns False."""
    text = message.lower()
    words = re.findall(r"[a-z0-9\u0900-\u097F]+", text)
    if "?" in text or not words or not _YES.union(_NEUTRAL).issuperset(words):
        return False
    return not _YES.isdisjoint(words) or any(phrase in " ".join(words) for phrase in _YES_PHRASES)


_ALLERGEN_WORD = r"(peanuts?|groundnuts?|tree[ -]?nuts?|nuts?|dairy|milk|lactose|gluten|wheat|soy|soya|eggs?|shellfish)"
_LIST = rf"{_ALLERGEN_WORD}(?:\s*(?:,|or|and|&|/)\s*(?:no\s+)?{_ALLERGEN_WORD})*"
_AVOID_PATTERNS = (
    re.compile(
        rf"\b(?:no|without|avoid|allergic to|allergy to|allergies to|intolerant to|cant have|cannot have|cant eat)"
        rf"\s+(?:any\s+)?(?P<items>{_LIST})\b"
    ),
    re.compile(rf"\b(?P<items>{_ALLERGEN_WORD})[ -](?:free|allergy|allergic|intolerant)\b"),
)


def stated_allergens(messages: list[str]) -> list[str]:
    """Allergens the user ruled out in conversation, enforced on every search and cart edit."""
    found: list[str] = []
    for message in messages:
        text = message.lower().replace("'", "").replace("’", "")
        for pattern in _AVOID_PATTERNS:
            for match in pattern.finditer(text):
                found += re.findall(_ALLERGEN_WORD, match["items"])
    return normalise_allergens(found)


_AMOUNT = r"(?:₹|rs\.?|inr)?\s*(?P<amount>\d[\d,]{1,6})\b"
_NOT_MONEY = r"(?!\s*(?:-|to)?\s*(?:min|hour|hr|km|people|person|%|cal|(?:rs\.?|rupees)?\s*(?:each|per|apiece)))"
_LIMIT_PATTERNS = (
    re.compile(
        r"\b(?:under|below|within|less than|not more than|no more than|max|maximum|max of|up ?to|budget|budget is|"
        rf"budget of)\s*{_AMOUNT}{_NOT_MONEY}"
    ),
    re.compile(rf"{_AMOUNT}\s*(?:rs|rupees|rupaye|rupay)?\s*(?:ke andar|ke neeche|ke niche|se kam|tak)\b"),
)
_NO_LIMIT = re.compile(r"\b(?:no|any|forget|ignore|drop|remove)\s+(?:the\s+|my\s+)?(?:budget|limit|price limit)\b")


def stated_limit(messages: list[str]) -> int | None:
    """The latest spending limit the user gave for this order, enforced on every preview."""
    limit = None
    for message in messages:
        text = message.lower()
        if _NO_LIMIT.search(text):
            limit = None
        for pattern in _LIMIT_PATTERNS:
            if match := pattern.search(text):
                limit = int(match["amount"].replace(",", ""))
    return limit


Language = Literal["English", "Hinglish", "Hindi"]

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# Romanised Hindi words that are not also English words.
_HINGLISH = re.compile(
    r"\b(haan|haanji|nahi|nahin|kuch|kya|mujhe|mera|meri|chahiye|chahte|karo|kar|karna|hai|hain|teekha|tikha|meetha|"
    r"halka|khana|khaana|bhook|jaldi|aur|wala|wali|mein|ke|ka|ki|se|bhi|abhi|theek|thik|bilkul|dijiye|bhai|yaar)\b"
)


def reply_language(messages: list[str]) -> Language:
    """The language to answer in. A short "yes" or "2" keeps the language of the message before it."""
    for message in reversed(messages):
        if _DEVANAGARI.search(message):
            return "Hindi"
        if _HINGLISH.search(message.lower()):
            return "Hinglish"
        if len(message.split()) > 2:
            break
    return "English"
