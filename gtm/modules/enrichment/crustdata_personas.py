"""Who to look for at an account when Crustdata finds people for it (track F).

The CRM has no per-motion persona setting: the Studio prospecting agent holds its own list in its prompt, which the CRM cannot read. So, in this order: the account's OWN research personas
(sourcing_accounts.research["personas"], free-text titles the research agent wrote for that account), else the default titles of its motion below. The defaults are seeded from the titles
the research agent most often wrote per motion (Data, /data/handover/CRUSTDATA-SIZING-24NOV.md, section 3, 24 Nov 2026). Rakesh can edit this file's lists later.
"""
from __future__ import annotations

from typing import Any

TARGET_PER_ACCOUNT = 5
MAX_TITLES = 8  # one search carries at most this many title conditions

_IMPLEMENTATION = ("Chief Operating Officer", "Chief Customer Officer", "VP Professional Services", "Head of Professional Services", "VP Implementation", "Head of Implementation", "Chief Product Officer", "Chief Technology Officer", "VP Customer Success")
DEFAULT_TITLES: dict[str, tuple[str, ...]] = {
    "M1": _IMPLEMENTATION,
    "M2": _IMPLEMENTATION,
    "M3": ("SAP Delivery Head", "Head of SAP Practice", "Head of Salesforce Practice", "Delivery Head", "Managing Director SAP", "Chief Financial Officer"),
    "M4": ("Chief Customer Officer", "VP Customer Support", "Head of Customer Support", "VP Customer Experience", "Director of Support Operations", "Head of Product Support"),
}
DEFAULT_TITLES["M5"] = DEFAULT_TITLES["M3"]  # partner motions share the partner list
FALLBACK_MOTION = "M2"  # an account with no motion yet is looked for like the larger group of Sales accounts


def _clean(values: Any) -> list[str]:
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, list):
        return []
    seen: dict[str, str] = {}
    for value in values:
        text = " ".join(str(value or "").split())
        if text and text.lower() not in seen:
            seen[text.lower()] = text
    return list(seen.values())


def titles_for(research_personas: Any, motion: str | None) -> tuple[list[str], str]:
    """(titles, where they came from): the account's research personas if it has any, else its motion's defaults."""
    own = _clean(research_personas)
    if own:
        return own[:MAX_TITLES], "the account's research"
    key = motion if motion in DEFAULT_TITLES else FALLBACK_MOTION
    return list(DEFAULT_TITLES[key])[:MAX_TITLES], f"the default titles for {key}"
