"""Annie approves a pending Assigned lead's account from the inbox: the SAME approval as Account Research (sourcing.review.approve), never a second flow.

Approving moves the lead's company row to the Account Backlog carrying its motion, exactly as there; the backlog then queues the prospecting run (plan_backlogged)
and assigning an AE there converts the lead. Who may approve is the row's section capability (sales or partner reviewer), checked by the same ``locked_rows``.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake import activity, domain_match, tabs
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.schemas import ActivateResult
from gtm.platform.auth import Actor
from gtm.modules.sourcing.models import SourcingAccountRecord as Row
from gtm.modules.sourcing.vocabulary import AGENCY_REVIEW
from gtm.platform.errors import Forbidden, NotFound, Unprocessable

# per section: the motions its leads may carry (the first is the default) and the status its research row waits in
QUEUE = {"partner": (("M3", "M5"), "pending_review"), "sales": (("M1", "M2", "M4"), AGENCY_REVIEW)}


async def ensure_row(session: AsyncSession, lead: Lead, section: str, now: datetime) -> Row:
    """The Account Research row the lead's company is approved through, made when none exists (a lead accepted by hand has none; an automatic one has had its own since assignment).

    The same shape the marketing flow and the events flow use for a company with no queue row: Annie's kind (agency review) for Sales, the partner reviewers' kind (pending review)
    for Partnerships, channel marketing, the lead as its source, and the account it already has linked (else the approval's backlog step makes it, once, by domain)."""
    domain = (lead.domain or "").strip().lower()
    account = await domain_match.find_one(session, domain)
    allowed, waiting = QUEUE[section]
    row = Row(
        id=uuid.uuid4(), section=section, motion=lead.motion if lead.motion in allowed else allowed[0], domain=domain, company_name=(account.name if account else None) or lead.company_name or domain,
        company_id=account.id if account else None, status=waiting, channel="marketing", source_id=f"lead:{lead.id}",
        research={"source": "marketing_lead", "lead_id": str(lead.id), "title": lead.title, "country": lead.country, "form": lead.form}, research_history=[], review_loop_state="none",
        routing_notes=[{"reason": "A marketing lead was assigned for this company; the reviewer approves it from the lead inbox.", "at": now.isoformat(), "routed_from": "marketing_lead"}],
        created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    return row


async def activate(session: AsyncSession, actor: Actor, lead_id: uuid.UUID, now: datetime) -> ActivateResult:
    from gtm.modules.sourcing import review

    lead = await session.get(Lead, lead_id)
    if lead is None:
        raise NotFound("That lead isn't in the inbox.")
    if lead.status not in tabs.STATUSES["assigned"]:
        raise Unprocessable("Only an assigned lead's account is approved from here.")
    found = (await tabs.derive(session, [lead]))[lead.id]
    if found.tag == "active":
        return ActivateResult(approved=False, note="This account is already active: there is nothing to approve.")
    if found.section is None:
        raise Unprocessable(found.why)
    if found.section not in tabs.allowed_sections(actor):
        raise Forbidden("Approving this account takes the Account Research review capability for its section.")
    row = (await tabs.rows_of(session, [lead])).get(lead.id) or await ensure_row(session, lead, found.section, now)
    outcome = await review.approve(session, actor.user_id, {found.section}, [row.id], now)
    if outcome.skipped:
        return ActivateResult(approved=False, company=row.company_name, note=outcome.skipped[0]["reason"])
    activity.add(session, lead.id, "annie_approved", f"Account approved from the inbox by {actor.name}: {row.company_name} goes to the Account Backlog for prospecting.", actor_id=actor.user_id, detail={"sourcing_account_id": str(row.id)})
    await session.commit()
    return ActivateResult(approved=True, company=row.company_name)
