"""Annie approves a pending Assigned lead's account from the inbox: the SAME approval as Account Research (sourcing.review.approve), never a second flow.

Approving moves the lead's company row to the Account Backlog carrying its motion, exactly as there; the backlog then queues the prospecting run (plan_backlogged)
and assigning an AE there converts the lead. Who may approve is the row's section capability (sales or partner reviewer), checked by the same ``locked_rows``.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake import activity, tabs
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.schemas import ActivateResult
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable


async def activate(session: AsyncSession, actor: Actor, lead_id: uuid.UUID, now: datetime) -> ActivateResult:
    from gtm.modules.sourcing import review

    lead = await session.get(Lead, lead_id)
    if lead is None:
        raise NotFound("That lead isn't in the inbox.")
    if lead.status not in tabs.STATUSES["assigned"]:
        raise Unprocessable("Only an assigned lead's account is approved from here.")
    found = (await tabs.derive(session, [lead]))[lead.id]
    if found.tag != "pending" or found.section is None:
        raise Unprocessable(found.why if found.tag == "pending" else "This account is already active: it needs no approval.")
    if found.section not in tabs.allowed_sections(actor):
        raise Forbidden("Approving this account takes the Account Research review capability for its section.")
    rows = await tabs.rows_of(session, [lead])
    row = rows[lead.id]
    outcome = await review.approve(session, actor.user_id, {found.section}, [row.id], now)
    if outcome.skipped:
        return ActivateResult(approved=False, company=row.company_name, note=outcome.skipped[0]["reason"])
    activity.add(session, lead.id, "annie_approved", f"Account approved from the inbox by {actor.name}: {row.company_name} goes to the Account Backlog for prospecting.", actor_id=actor.user_id, detail={"sourcing_account_id": str(row.id)})
    await session.commit()
    return ActivateResult(approved=True, company=row.company_name)
