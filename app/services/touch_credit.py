"""Whose number a call, email or LinkedIn touch is on the legacy dashboard (Rakesh, 15 Nov 2026).

The same rule as the rebuilt analytics (gtm.platform.ownership.TouchOwners): the touch counts for a rep only if that rep is
the account's current AE or SDR; an account nobody owns, or no account, is Unassigned (key None); a touch on somebody else's
account counts for nobody. One reader, so the leaderboard, the scorecard and the Activity tab agree.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.touch_owners import touch_owners
from gtm.platform.ownership import TouchOwners

# Never a real user: ``_is_rep`` and every ``in filter_rep_ids`` test reject it, so a touch that counts for nobody drops out of every count.
NOT_COUNTED = UUID(int=0)


async def owners_of(session: AsyncSession) -> TouchOwners:
    """Current account owners for the session's workspace, read once per session."""
    info = getattr(session, "info", None)
    cached = info.get("touch_owners") if isinstance(info, dict) else None
    if cached is None:
        cached = await touch_owners(session)
        if isinstance(info, dict):
            info["touch_owners"] = cached
    return cached


def credited(owners: TouchOwners, rep_id: UUID | None, contact_id: UUID | None, deal_id: UUID | None) -> UUID | None:
    """The rep a touch counts for, None for Unassigned, or ``NOT_COUNTED``."""
    credit = owners.credit(rep_id, contact_id, deal_id)
    return credit.rep if credit.counts else NOT_COUNTED
