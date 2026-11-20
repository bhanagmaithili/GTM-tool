"""Who reviews which FAQ suggestion: Sales reviewers (``review_sales_sourcing``) and Partnerships reviewers (``review_partner_faq``).

A suggestion is classified from ``added_via`` (free text, no migration): ``*_partner`` (email_partner, meeting_partner, single_call_partner: every source was Partnerships') is Partnerships'; ``*_mixed`` (Sales and Partnerships sources together) goes to both; a Zippy suggestion added inside the Partnerships workspace is Partnerships'; everything else is Sales'. Admins hold both capabilities implicitly, and a person holding both is one reviewer, never two.
"""
from __future__ import annotations

from typing import Any

SALES, PARTNER = "review_sales_sourcing", "review_partner_faq"
PARTNER_SUFFIX, MIXED_SUFFIX = "_partner", "_mixed"
CAPABILITY = {"sales": SALES, "partner": PARTNER}


def audience(added_via: str | None, workspace: str | None = None) -> frozenset[str]:
    """Which review groups ("sales", "partner") a suggestion goes to."""
    via = added_via or ""
    if via.endswith(PARTNER_SUFFIX):
        return frozenset({"partner"})
    if via.endswith(MIXED_SUFFIX):
        return frozenset({"sales", "partner"})
    return frozenset({"partner"}) if workspace in ("partner",) else frozenset({"sales"})


def held(can: Any) -> frozenset[str]:
    """The review groups a person belongs to, from a ``can(capability)`` check (an Actor's, or a set's membership)."""
    return frozenset(group for group, capability in CAPABILITY.items() if can(capability))


def sees(groups: frozenset[str], added_via: str | None, workspace: str | None = None) -> bool:
    return bool(groups & audience(added_via, workspace))
