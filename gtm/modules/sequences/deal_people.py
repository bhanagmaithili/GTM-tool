"""No outreach to anyone at an account while it has a deal on hold (Rakesh, 16 Nov 2026: "None of their prospects should get any outreach
from our end till they're moved out of on hold").

While an account has a deal parked in one of PARKED_DEAL_STAGES, none of its people can be added to a campaign, however they are added
(one by one, Start campaign, an event, lead automation, the Monday drafts, everyone at the account), in Sales or Partnerships, and nobody
can override it. For a campaign already running, each step that comes due is held with a note (outreach/fit_hold.py); the campaign is
never ended for the rep. The release is automatic: once the deal leaves On hold the hold stops applying, and the held steps go back to the
rep to approve again. Open deals are not this rule's: rules.checks' own judgement calls for them (a teammate's open deal, a late stage,
the people on a discovery call) are unchanged. Deals of both workspaces count, as all outreach suppression does (46.4).
"""
from __future__ import annotations

import uuid
from collections.abc import Collection

from sqlalchemy import String, column, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform import workspace

# The stages that pause a whole account's outreach: On hold in the Sales pipeline and in the Partnerships one. Nurture, backlog and cold
# stay allowed for now: add a stage here to pause its account too.
PARKED_DEAL_STAGES: tuple[str, ...] = ("on_hold", "p_on_hold")
REASON = "This account has an on-hold deal: outreach paused until it moves out of on hold."
_deals = workspace.both_table("deals", column("id", UUID), column("company_id", UUID), column("stage", String), column("deleted_at"))
# An account's parked deal, for every person whose account is the deal's.
_parked_at = (_deals.c.company_id == ProspectRecord.company_id) & _deals.c.deleted_at.is_(None) & _deals.c.stage.in_(PARKED_DEAL_STAGES)


async def paused(session: AsyncSession, contact_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Which of these people are at an account with a deal on hold. One query."""
    if not contact_ids:
        return set()
    return set((await session.scalars(select(ProspectRecord.id).join(_deals, _parked_at).where(ProspectRecord.id.in_(list(contact_ids))))).all())


async def paused_enrollments(session: AsyncSession, enrollment_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Which of these enrollments are for someone at an account with a deal on hold. One query."""
    if not enrollment_ids:
        return set()
    return set((await session.scalars(
        select(EnrollmentRecord.id).join(ProspectRecord, ProspectRecord.id == EnrollmentRecord.contact_id).join(_deals, _parked_at).where(EnrollmentRecord.id.in_(list(enrollment_ids)))
    )).all())  # fmt: skip
