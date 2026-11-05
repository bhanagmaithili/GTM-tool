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


# A finance title that also names another job ("CFO & COO", "VP Finance and Operations") isn't treated as finance yet:
# Rakesh decides those from Data's dry run (5 Nov 2026).
_OTHER_JOBS = ("operations", "operating", "strategy", "administration", "admin", "people", "hr", "technology", "it", "engineering")


def is_finance_title(title: str | None) -> bool:
    """A finance title and nothing else, by the persona rule's own words. Nobody with one is put in a campaign or sent anything (5 Nov 2026)."""
    text = (title or "").lower()
    return _has_term(text, NOT_A_PERSONA) and not _has_term(text, _ECONOMIC_BUYER + _CHAMPION + _TECHNICAL_EVALUATOR + _OTHER_JOBS)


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
