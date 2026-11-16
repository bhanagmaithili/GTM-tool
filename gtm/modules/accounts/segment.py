"""The Tier 1 and segment filters (G-04, second pass): one read-only rule every report and list shares.

``abm_tier``: tier_1, tier_2, tier_3 or ``__empty__`` (not on the hunt list). ``segment`` is the account's Sales motion (M1, M2, M4 or ``__empty__``).
Nothing here writes. Several values of one kind are alternatives; the two kinds both have to hold.
"""
from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import func, or_

from gtm.modules.accounts.vocabulary import EMPTY

TierValue = Literal["tier_1", "tier_2", "tier_3", "__empty__"]
SegmentValue = Literal["M1", "M2", "M4", "__empty__"]
TIER_VALUES = ("tier_1", "tier_2", "tier_3")
SEGMENT_VALUES = ("M1", "M2", "M4")


def one_of(column: Any, values: tuple[str, ...] | list[str]) -> Any | None:
    """The column is one of the values, or empty when ``__empty__`` is among them. None when nothing is asked."""
    real = [v.lower() for v in values if v != EMPTY]
    clauses = []
    if real:
        clauses.append(func.lower(column).in_(real))
    if EMPTY in values:
        clauses.append(or_(column.is_(None), column == ""))
    return or_(*clauses) if clauses else None


def matches(abm_tier: str | None, motion: str | None, tiers: tuple[str, ...] | list[str], segments: tuple[str, ...] | list[str]) -> bool:
    """The same rule on values already in memory (an event's account rows)."""
    def hit(value: str | None, asked: tuple[str, ...] | list[str]) -> bool:
        return not asked or (EMPTY in asked and not value) or (value or "").lower() in {a.lower() for a in asked if a != EMPTY}
    return hit(abm_tier, tiers) and hit(motion, segments)
