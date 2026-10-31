"""Reading a title for what it means to Beacon: who counts as a core contact, and what part they play.

The spec points at a persona config (31.4) that doesn't exist yet, so this is that config until there is one: people who run
implementation, professional services, delivery or customer success, and the executives above them.
"""
from __future__ import annotations

import re

from gtm.modules.meetings.levels import seniority

_FUNCTION = re.compile(
    r"\b(professional services|implementations?|onboarding|services|delivery|deployment|customer success|client success|customer experience|solutions? consult\w*|ps|cs)\b",
    re.IGNORECASE,
)
_TOP = re.compile(r"\b(ceo|coo|chief executive|chief operating|chief customer|chief services?|cco|president|founder|co-?founder|managing director|general manager)\b", re.IGNORECASE)
_LEADER = re.compile(r"\b(manager|lead|principal|senior)\b", re.IGNORECASE)


def director_or_above(title: str | None) -> bool:
    return seniority(title) is not None


def read(title: str | None) -> tuple[str, str]:
    """(persona_match, buying_role) for a title. Anything it can't place waits for a person to look (spec 20.5)."""
    text = title or ""
    level = seniority(text)
    in_function = bool(_FUNCTION.search(text))
    if _TOP.search(text) or (in_function and level in ("exec", "vp")):
        return "core", "economic_buyer"
    if in_function and (level == "director" or _LEADER.search(text)):
        return "core", "champion"
    return "adjacent", "adjacent"


def status_for(persona_match: str) -> str:
    return "ready" if persona_match == "core" else "pending_review"
