"""Settings → Outreach → Check email domains with AI before flagging (R25): the on/off switch and a status line, and an account's AI-accepted domains.

The check itself is prospect_runs/domain_fit.py. Admins switch it; anyone who can edit an account can remove a domain the AI accepted for it,
and a removed domain is never asked about or accepted again.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import service as accounts
from gtm.modules.prospect_runs import domain_fit
from gtm.modules.prospect_runs.domain_fit_models import AcceptedEmailDomainRecord as Row
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.types import UtcDatetime

NOT_SET_UP = "The Studio agent for this check isn't set up yet, so nothing is checked and every flag shows as it does today. An admin sets it up in Settings > Agents & Workflows (job email.domain_fit)."


class DomainCheckStatus(BaseModel):
    on: bool
    can_edit: bool
    cap_per_hour: int = Field(description="At most this many company and domain pairs are asked in an hour.")
    per_run: int
    agent_ready: bool = Field(description="The Studio agent's job slot is on and has its ID.")
    checks_24h: int = Field(description="Pairs asked in the last 24 hours.")
    accepted_24h: int = Field(description="Of those, how many the AI accepted, so their people aren't flagged.")
    flagged_24h: int = Field(description="Of those, how many stay flagged, with the AI's reason.")
    waiting_24h: int = Field(description="Of those, how many have no answer yet.")
    note: str | None


class DomainCheckSwitch(BaseModel):
    on: bool


class AiAcceptedDomain(BaseModel):
    domain: str
    reason: str | None
    relation: str | None
    confidence: str | None
    accepted_at: UtcDatetime | None


async def status(session: AsyncSession, actor: Actor, now: datetime) -> DomainCheckStatus:
    slot = await session.get(StudioJobSlotRecord, domain_fit.SLOT)
    ready = slot is not None and slot.ready
    rows = (await session.scalars(select(Row).where(Row.asked_at >= now - timedelta(hours=24)))).all()
    answered = [row for row in rows if not domain_fit.in_flight(row)]
    accepted = sum(1 for row in answered if domain_fit.accepts(row))
    return DomainCheckStatus(
        on=await domain_fit.is_on(session), can_edit=actor.is_admin, cap_per_hour=domain_fit.HOURLY_CAP, per_run=domain_fit.BATCH, agent_ready=ready,
        checks_24h=len(rows), accepted_24h=accepted, flagged_24h=len(answered) - accepted, waiting_24h=len(rows) - len(answered), note=None if ready else NOT_SET_UP,
    )  # fmt: skip


async def switch(session: AsyncSession, actor: Actor, on: bool, now: datetime) -> DomainCheckStatus:
    if not actor.is_admin:
        raise Forbidden("Only an admin can switch the AI check of email domains.")
    await domain_fit.set_on(session, on)
    await session.commit()
    return await status(session, actor, now)


async def accepted_for(session: AsyncSession, account_id: uuid.UUID) -> list[AiAcceptedDomain]:
    """The domains the AI accepted for this account that are in force. None while the switch is off, as the flags then show as they did before."""
    if not await domain_fit.is_on(session):
        return []
    rows = (await session.scalars(select(Row).where(Row.company_id == account_id, Row.removed_at.is_(None)).order_by(Row.domain))).all()
    return [AiAcceptedDomain(domain=row.domain, reason=row.reason, relation=row.relation, confidence=row.confidence, accepted_at=row.answered_at) for row in rows if domain_fit.accepts(row)]


async def remove(session: AsyncSession, actor: Actor, account_id: uuid.UUID, domain: str, now: datetime) -> list[AiAcceptedDomain]:
    """A person takes an AI-accepted domain off the account. Its people are flagged again at once, and the pair is never asked or accepted again."""
    await accounts.ensure_can_edit(session, actor, account_id)
    row = await session.scalar(select(Row).where(Row.company_id == account_id, Row.domain == domain.strip().lower(), Row.removed_at.is_(None)).with_for_update())
    if row is None:
        raise NotFound("That domain isn't on this account's AI-accepted list.")
    row.removed_at, row.removed_by = now, actor.user_id
    await session.commit()
    return await accepted_for(session, account_id)
