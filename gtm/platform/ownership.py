"""Whose number a meeting is (Rakesh, 14 Nov 2026): the deal's AE; with no deal, or a deal nobody owns, the account's AE; else nobody.

Attending, being invited and owning the calendar entry never give credit. One rule for the new analytics and the legacy dashboard.
"""
from __future__ import annotations

import uuid


def credited_ae(deal_ae: uuid.UUID | None, account_ae: uuid.UUID | None) -> uuid.UUID | None:
    """The AE a meeting counts for, or None (shown as Unassigned)."""
    return deal_ae or account_ae


def why(deal_ae: uuid.UUID | None, account_ae: uuid.UUID | None) -> str:
    """The reason a list row shows next to the rep."""
    return "Deal's AE" if deal_ae else "Account's AE (no deal AE)" if account_ae else "Nobody owns it"
