"""Which deal stages are closed or parked, for the deal cycle's scans and nudges.

Sales' are named in ``vocabulary.CLOSED``. The partner pipeline's own stages (``p_lost``, ``p_dormant``, ``p_not_a_fit``, ``p_on_hold`` and whatever an admin adds
to its closed group) are read from the partner stage settings, so a partner deal in one of them is never scanned or nudged, however the stages are edited
(Rakesh, 12 Nov 2026).
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.vocabulary import CLOSED
from gtm.modules.deals import partner_stages


# The built-in partner closed stages, for SQL that can't wait on a read of the settings (the meetings list's "brief due" flag). Admin-added closed stages are only in closed_stages().
BUILT_IN_CLOSED: tuple[str, ...] = (*CLOSED, *(row["id"] for row in partner_stages.DEFAULT_STAGES if row["group"] != "active"))


async def partner_closed(session: AsyncSession) -> set[str]:
    """Partner stages that are not in the active group, or that the partner funnel lists as inactive."""
    saved, funnel = await partner_stages.stored(session)
    rows = saved if isinstance(saved, list) and saved else partner_stages.DEFAULT_STAGES
    closed = {str(row["id"]) for row in rows if isinstance(row, dict) and row.get("id") and row.get("group") != "active"}
    inactive = (funnel or {}).get("inactive") if isinstance(funnel, dict) else None
    return closed | {str(stage) for stage in (inactive if isinstance(inactive, list) else partner_stages.DEFAULT_FUNNEL["inactive"] if not funnel else [])}


async def closed_stages(session: AsyncSession) -> tuple[str, ...]:
    """Every stage, sales or partner, where a deal is closed or parked."""
    return (*CLOSED, *sorted(await partner_closed(session)))
