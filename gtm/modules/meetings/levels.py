"""Who's in the room: attendee seniority and the suggested L1/L2/L3 call level.

The same rules as the legacy classifier (app/services/call_levels.py), so a
suggestion here matches the one the sync stores. Seniority also decides credit:
a demo held with a VP, Head or C-level is a Direct SQL for the SDR who booked it.
"""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel

Seniority = Literal["exec", "vp", "director"]

# Word boundaries, not substrings: "AVP" must not read as VP, and "VP, Implementation"
# must not read as "president" (hence fusing "vice president" before matching).
_EXEC = re.compile(
    r"\b(svp|evp|cvp|senior\s+vice\s?president|executive\s+vice\s?president|sr\.?\s+vice\s?president|president|chief"
    r"|ceo|cto|coo|cfo|cio|cpo|cro|cmo|cdo|ciso|cxo|chro|cco|cso|cao|founder|co-?founder|owner|managing\s+partner)\b",
    re.IGNORECASE,
)
_VP = re.compile(r"\b(vp|vice\s?president|head\s+of)\b", re.IGNORECASE)
_DIRECTOR = re.compile(r"\b(avp|associate\s+vice\s?president|assistant\s+vice\s?president|director)\b", re.IGNORECASE)


def _normalize(title: str | None) -> str:
    text = re.sub(r"\s+", " ", str(title or "")).strip().lower()
    text = re.sub(r"\bvice[\s-]?president\b", "viceQpresident", text)
    return re.sub(r"\b(senior|sr\.?|executive|exec\.?)\s+viceQpresident\b", r"\1 vice president", text)


def seniority(title: str | None) -> Seniority | None:
    """exec (SVP-plus, C-level, founder), vp (VP or Head of), director (Director or AVP), else None."""
    text = _normalize(title)
    if not text:
        return None
    if _EXEC.search(text):
        return "exec"
    plain = text.replace("viceQpresident", "vice president")
    # AVP and "associate/assistant vice president" are the Director band, not VP.
    if _DIRECTOR.search(plain):
        return "director"
    return "vp" if _VP.search(plain) else None


class LevelSuggestion(BaseModel):
    """What the attendee list implies, and how much of it could be seen."""

    level: str | None
    confidence: Literal["high", "low"]
    rationale: str
    external_count: int
    titles_known: int


def _label(attendee: dict[str, Any]) -> str:
    who = attendee.get("name") or attendee.get("email") or "unknown attendee"
    return f"{who} ({attendee['title']})" if attendee.get("title") else str(who)


def suggest_level(external: list[dict[str, Any]]) -> LevelSuggestion:
    """L3 by seniority first (a lone SVP is L3), then L2 by group size, else L1."""
    count = len(external)
    known = sum(1 for a in external if a.get("title"))
    if not count:
        return LevelSuggestion(level=None, confidence="high", rationale="No one from outside Beacon is on the invite.", external_count=0, titles_known=0)
    senior = [_label(a) for a in external if seniority(a.get("title")) == "exec"]
    if senior:
        return LevelSuggestion(level="L3", confidence="high", rationale=f"SVP-plus on the invite: {', '.join(senior)}.", external_count=count, titles_known=known)
    if count >= 2:
        if known == count:
            return LevelSuggestion(level="L2", confidence="high", rationale=f"{count} people from their side, none SVP-plus.", external_count=count, titles_known=known)
        missing = count - known
        rationale = f"{count} people from their side, so L2 by group size, but {missing} have no title on record: an SVP-plus can't be ruled out."
        return LevelSuggestion(level="L2", confidence="low", rationale=rationale, external_count=count, titles_known=known)
    only = external[0]
    if not only.get("title"):
        rationale = f"One person from their side ({_label(only)}) with no title on record. Confirm their seniority: a solo SVP-plus is L3."
        return LevelSuggestion(level="L1", confidence="low", rationale=rationale, external_count=1, titles_known=0)
    if seniority(only.get("title")) in ("vp", "director"):
        return LevelSuggestion(level="L1", confidence="high", rationale=f"A solo {only['title']}.", external_count=1, titles_known=1)
    rationale = f"One person from their side ({_label(only)}), outside the Director/VP band the SOP describes."
    return LevelSuggestion(level="L1", confidence="low", rationale=rationale, external_count=1, titles_known=1)
