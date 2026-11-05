"""
Persona classifier — maps contact title + seniority to one of:
  economic_buyer | champion | technical_evaluator | unknown
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from gtm.modules.prospects.persona import NOT_A_PERSONA

if TYPE_CHECKING:
    from app.models.contact import Contact

_ECONOMIC_BUYER = [
    "ceo", "coo", "president", "chief executive", "chief operating",
    "founder", "cofounder", "owner", "managing director", "general manager",
]
# Finance isn't a buyer we target (gtm.modules.prospects.persona.NOT_A_PERSONA).
_NOT_A_PERSONA = list(NOT_A_PERSONA)
_CHAMPION = [
    "chro", "chief people", "vp hr", "vp of hr", "vp people", "vp of people",
    "head of hr", "head of people", "director of hr", "hr director",
    "people operations", "hr manager", "director of people", "talent acquisition",
    "learning",
]
_TECHNICAL_EVALUATOR = [
    "cto", "chief technology", "vp engineering", "vp of engineering",
    "director of engineering", "head of engineering", "solution architect",
    "it director", "it manager", "technical lead", "tech lead",
    "staff engineer", "principal engineer", "devops", "platform",
]


def _has_term(text: str, terms: list[str]) -> bool:
    """Whole words only: "cto" is inside "director", and "coo" inside "coordinator"."""
    return any(re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", text) for term in terms)


def classify_persona(contact: "Contact") -> str:
    title = (contact.title or "").lower()

    if _has_term(title, _NOT_A_PERSONA):
        return "unknown"

    if _has_term(title, _ECONOMIC_BUYER):
        return "economic_buyer"

    if _has_term(title, _CHAMPION):
        return "champion"

    if _has_term(title, _TECHNICAL_EVALUATOR):
        return "technical_evaluator"

    # Fallback: use seniority level when title is ambiguous
    seniority = (contact.seniority or "").lower()
    if seniority in ("c_suite", "csuite", "c-suite", "founder", "owner"):
        return "economic_buyer"
    if seniority in ("vp", "director") and not title:
        return "economic_buyer"

    return "unknown"
