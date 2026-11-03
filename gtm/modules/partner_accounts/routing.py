"""Sending an account to Partnerships from the sales side (Rakesh, 3 Nov; spec 46.6).

- Annie, reviewing Account Research, finds a company is a partner, not a customer: it goes to Partner sourcing's review
  queue with what research found, and its sales row closes as routed there, kept in its history.
- Avinash, in Marketing Inbound, sees an MQL is a partner: its company goes straight to the partner backlog, unassigned,
  for the partnerships team to assign.

Nothing on the sales side is undone: the company's sales AE and SDR, its prospects and any sales campaign stay as they
are (campaigns never end on their own). If Sales owns it, it shows in both workspaces.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing.models import SourcingAccountRecord as S
from gtm.modules.sourcing.review import Outcome, locked_rows, note_on
from gtm.modules.sourcing.vocabulary import AGENCY_REVIEW, OPEN_STATUSES
from gtm.platform.errors import NotFound
from gtm.platform.types import utc_now_naive

ROUTED = "routed_to_partnerships"
PARTNER_MOTION = "M3"


async def _partner_row(session: AsyncSession, domain: str) -> S | None:
    return await session.scalar(select(S).where(S.section == "partner", S.domain == domain, S.is_test.is_(False)).limit(1))


def _new(domain: str, name: str, company_id: uuid.UUID | None, status: str, now: datetime, **extra: object) -> S:
    return S(
        id=uuid.uuid4(), section="partner", motion=PARTNER_MOTION, domain=domain, company_name=name, company_id=company_id, status=status, is_test=False,
        research_history=[], review_loop_state="none", created_at=now, updated_at=now, **extra,
    )  # fmt: skip


async def from_research(session: AsyncSession, actor_id: uuid.UUID, ids: list[uuid.UUID], now: datetime) -> Outcome:
    """Account Research rows to Partner sourcing's review queue, research and all. Each sales row closes as routed."""
    outcome = Outcome()
    for row in await locked_rows(session, {"sales"}, ids):
        if row.status not in (*OPEN_STATUSES, AGENCY_REVIEW) or row.is_test:
            outcome.skipped.append({"company": row.company_name, "reason": f"It's {row.status.replace('_', ' ')}, not waiting for review"})
            continue
        if await _partner_row(session, row.domain) is None:
            note = {"motion": PARTNER_MOTION, "run_id": None, "reason": "Routed from Account Research", "routed_from": "sales", "at": now.isoformat()}
            session.add(_new(row.domain, row.company_name, row.company_id, "pending_review", now, research=dict(row.research or {}), tier=row.tier, routing_notes=[note]))
        row.status, row.ignore_reason, row.review_after = "ignored", ROUTED, None
        row.reviewed_by_id, row.reviewed_at, row.updated_at = actor_id, now, now
        note_on(session, row, actor_id, "Routed to Partnerships.", "note", now)
        outcome.changed += 1
    await session.commit()
    return outcome


async def from_marketing(session: AsyncSession, company_id: uuid.UUID, now: datetime | None = None) -> bool:
    """A Marketing Inbound company to the partner backlog, unassigned. False when it's already in Partner sourcing."""
    now = now or utc_now_naive()
    company = await session.get(AccountRecord, company_id)
    if company is None or company.deleted_at is not None:
        raise NotFound("That account isn't here any more.")
    if await _partner_row(session, company.domain) is not None:
        return False
    session.add(_new(company.domain, company.name, company.id, "approved", now, backlog_at=now, research={}, routing_notes=[{"motion": PARTNER_MOTION, "run_id": None, "reason": "Routed from Marketing Inbound", "routed_from": "marketing", "at": now.isoformat()}]))
    await session.commit()
    return True
