"""Buying-committee persona from title and seniority, ported from app/services/persona_classifier.py."""
from __future__ import annotations

import re

_ECONOMIC_BUYER = (
    "ceo", "coo", "president", "chief executive", "chief operating", "founder", "cofounder", "owner", "managing director", "general manager",
)  # fmt: skip
# Finance isn't a buyer we target (Rakesh, 4 Nov: "CFO — remove persona"): no persona, whatever the seniority.
NOT_A_PERSONA = ("cfo", "chief financial", "vp finance", "vp of finance", "director of finance", "head of finance", "finance director")
_CHAMPION = (
    "chro", "chief people", "vp hr", "vp of hr", "vp people", "vp of people", "head of hr", "head of people",
    "director of hr", "hr director", "people operations", "hr manager", "director of people",
    "talent acquisition", "learning",
)  # fmt: skip
_TECHNICAL_EVALUATOR = (
    "cto", "chief technology", "vp engineering", "vp of engineering", "director of engineering",
    "head of engineering", "solution architect", "it director", "it manager", "technical lead", "tech lead",
    "staff engineer", "principal engineer", "devops", "platform",
)  # fmt: skip


def _has_term(text: str, terms: tuple[str, ...]) -> bool:
    """Whole words only: "cto" is inside "director", and "coo" inside "coordinator"."""
    return any(re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", text) for term in terms)


def is_not_a_persona(title: str | None) -> bool:
    return _has_term((title or "").lower(), NOT_A_PERSONA)


def classify_persona(title: str | None, seniority: str | None) -> str:
    """economic_buyer, champion, technical_evaluator or unknown."""
    text = (title or "").lower()
    if _has_term(text, NOT_A_PERSONA):
        return "unknown"
    if _has_term(text, _ECONOMIC_BUYER):
        return "economic_buyer"
    if _has_term(text, _CHAMPION):
        return "champion"
    if _has_term(text, _TECHNICAL_EVALUATOR):
        return "technical_evaluator"
    # An ambiguous title falls back to seniority.
    level = (seniority or "").lower()
    if level in ("c_suite", "csuite", "c-suite", "founder", "owner"):
        return "economic_buyer"
    if level in ("vp", "director") and not text:
        return "economic_buyer"
    return "unknown"
