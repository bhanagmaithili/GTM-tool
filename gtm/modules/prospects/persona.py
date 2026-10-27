"""Buying-committee persona from title and seniority, ported from app/services/persona_classifier.py."""
from __future__ import annotations

_ECONOMIC_BUYER = (
    "ceo", "cfo", "coo", "president", "chief executive", "chief financial", "chief operating", "vp finance",
    "vp of finance", "director of finance", "founder", "owner", "managing director", "general manager",
)  # fmt: skip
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


def classify_persona(title: str | None, seniority: str | None) -> str:
    """economic_buyer, champion, technical_evaluator or unknown."""
    text = (title or "").lower()
    if any(term in text for term in _ECONOMIC_BUYER):
        return "economic_buyer"
    if any(term in text for term in _CHAMPION):
        return "champion"
    if any(term in text for term in _TECHNICAL_EVALUATOR):
        return "technical_evaluator"
    # An ambiguous title falls back to seniority.
    level = (seniority or "").lower()
    if level in ("c_suite", "csuite", "c-suite", "founder", "owner"):
        return "economic_buyer"
    if level in ("vp", "director") and not text:
        return "economic_buyer"
    return "unknown"
