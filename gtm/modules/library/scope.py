"""Who sees a Data room item: Sales, Partnerships, or both.

An item's ``scope`` is ``sales``, ``partner`` or ``shared`` (common collateral). A motion (M1 to M5) decides the side when
it is set: M3 and M5 are Partnerships', the others Sales'. With no motion the scope is whatever was chosen. A page keeps to
the workspace it is working in (``X-Workspace``) and sees that side's items and the shared ones.
"""
from __future__ import annotations

from typing import Any

from gtm.platform import workspace

SALES, PARTNER, SHARED = "sales", "partner", "shared"
SCOPES = (SALES, PARTNER, SHARED)
MOTIONS = ("M1", "M2", "M3", "M4", "M5")
# Partnerships' motions (46.10); the Sales Library's agent runs use the same two.
PARTNER_MOTIONS = ("M3", "M5")


def side_of(motion: str | None, scope: str | None) -> str:
    """The scope an item is stored with: its motion's side, else the one chosen, else Sales."""
    if motion:
        return PARTNER if motion in PARTNER_MOTIONS else SALES
    return scope if scope in SCOPES else SALES


def seen_by(column_: Any, session: Any = None) -> Any:
    """A read's filter on ``scope``: this workspace's items and the shared ones."""
    return column_.in_((workspace.current(session), SHARED))


def visible_to(scope: str, session: Any = None) -> bool:
    return scope in (workspace.current(session), SHARED)
