"""The name of the AI companion, which the person may change."""

from __future__ import annotations

import re
from unicodedata import category

DEFAULT_NAME = "Clara"
LONGEST_NAME = 20

# TherapAI must never pass for a professional.
_TITLES = re.compile(
    r"\b(?:dr|doc|doctor|prof|professor|nurse|therapist|psychologist|psychiatrist"
    r"|psychotherapist|counsell?or|clinician|physician|md|phd)\b",
    re.IGNORECASE,
)
_BETWEEN_LETTERS = " '’.-"


def _is_name(text: str) -> bool:
    """Accept letters of any script, with the marks that some scripts add to them."""

    return text[0].isalpha() and all(
        letter in _BETWEEN_LETTERS or category(letter)[0] in "LM" for letter in text
    )


def clean_name(text: str) -> str:
    """Return a usable name, or raise ValueError with a sentence for the person."""

    name = " ".join(text.split())
    if not name:
        return DEFAULT_NAME
    if len(name) > LONGEST_NAME:
        raise ValueError(f"Choose a name of up to {LONGEST_NAME} letters.")
    if not _is_name(name):
        raise ValueError("Use letters only. Spaces, hyphens and apostrophes are fine.")
    if _TITLES.search(name.replace(".", " ")):
        raise ValueError("Choose a name without a professional title. This is an AI, not a clinician.")
    return name


def name_instruction(name: str) -> str:
    return (
        f'Your name is "{name}". The user may have changed it during the conversation, so do not '
        "comment on or apologise for an earlier name. It is only a name: always say plainly that "
        "you are an AI when the user asks who or what you are, or seems to take you for a person. "
        "When they only ask your name, just give it. Otherwise do not mention it."
    )
