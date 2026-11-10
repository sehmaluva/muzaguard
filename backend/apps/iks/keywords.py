"""Keyword rules that map a resident's own words to an indicator code.

This file is the matcher a dissertation can cite. It is a dictionary, not a
model. Each indicator code has English and Shona phrases. A report matches a
code when any phrase appears in the message after a simple normalisation:

- case is ignored
- accents are stripped (``é`` is treated as ``e``)
- punctuation is treated as a space
- underscores are treated as spaces, so ``R1`` matches ``river above tree marks``

A phrase matches only as whole words, so ``mud`` does not match ``muddy``.
One message may match more than one code. The codes are returned in the same
order as ``INDICATOR_KEYWORDS``.

Confidence
----------
``extract_confidence`` reads a number from 1 to 5.

1. A labelled value wins: ``confidence 4`` or ``chivimbo 4`` (the last label).
2. Otherwise the last standalone digit from 1 to 5 is used.
3. If the message has no such number, the confidence is
   ``DEFAULT_FREE_TEXT_CONFIDENCE``, which is 3.

The code-plus-confidence format (``R1 4``) is handled before this
dictionary, in ``apps.iks.services``. That path still requires a confidence
from 1 to 5 and does not fall back to the default.
"""

from __future__ import annotations

import re
import unicodedata

# Used when a free-text observation does not contain a confidence from 1 to 5.
DEFAULT_FREE_TEXT_CONFIDENCE = 3

# Order is the order in which matched codes are stored and shown.
from .registry import MENU_INDICATORS

INDICATOR_KEYWORDS = {
    row["code"]: {"en": [row["name_en"], row["meaning_en"]], "sn": [row["name_sn"]]}
    for row in MENU_INDICATORS
}

_LABELLED_CONFIDENCE = re.compile(
    r"\b(?:confidence|chivimbo|conf)\s*[:\-]?\s*([1-5])\b",
    re.IGNORECASE,
)
_STANDALONE_CONFIDENCE = re.compile(r"\b([1-5])\b")


def normalize_text(value: str) -> str:
    """Lowercase text with accents and punctuation removed."""

    decomposed = unicodedata.normalize("NFKD", value or "")
    without_marks = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    lowered = without_marks.lower().replace("_", " ")
    cleaned = re.sub(r"[^a-z0-9\s]", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def _phrase_in(text: str, phrase: str) -> bool:
    if not phrase:
        return False
    pattern = r"(?:^|\s)" + re.escape(phrase) + r"(?:$|\s)"
    return re.search(pattern, text) is not None


def match_indicator_codes(text: str) -> list[str]:
    """Return every indicator code whose phrases appear in ``text``.

    Codes follow the order of ``INDICATOR_KEYWORDS``. An empty list means
    the words did not match a known sign.
    """

    haystack = normalize_text(text)
    if not haystack:
        return []
    matched = []
    for code, languages in INDICATOR_KEYWORDS.items():
        phrases = []
        for group in languages.values():
            phrases.extend(group)
        # The code itself is a phrase, so ``river above tree marks`` matches R1
        # even when a resident types the code without a confidence number.
        phrases.append(code.replace("_", " "))
        if any(_phrase_in(haystack, normalize_text(phrase)) for phrase in phrases):
            matched.append(code)
    return matched


def extract_confidence(text: str) -> int:
    """Return a confidence from 1 to 5, or ``DEFAULT_FREE_TEXT_CONFIDENCE``.

    See the module docstring for the order of the rules.
    """

    normalized = normalize_text(text)
    labelled = _LABELLED_CONFIDENCE.findall(normalized)
    if labelled:
        return int(labelled[-1])
    standalone = _STANDALONE_CONFIDENCE.findall(normalized)
    if standalone:
        return int(standalone[-1])
    return DEFAULT_FREE_TEXT_CONFIDENCE
