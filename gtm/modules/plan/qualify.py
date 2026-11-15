"""The AE's call on a first meeting: qualified (and the account's motion), not qualified, or a no-show."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import motion as account_motion
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.meetings import repo as meeting_repo
from gtm.modules.plan import first_meetings
from gtm.modules.plan.first_meetings import Context, COMPANIES, DEALS, MEETINGS
from gtm.modules.plan.models import QualificationRecord
from gtm.modules.plan.schemas import CHECKS, FirstMeeting, FirstMeetingDetail, QualificationIn
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform import workspace
from gtm.platform.errors import Forbidden, NotFound, Unprocessable

CHECK_LABELS = {
    "vp_attended": "someone at VP level or above attended",
    "economic_buyer": "you know who the economic buyer is",
    "pain": "there's real pain Beacon solves",
    "timeline": "they want to act within 6-8 months",
    "roi": "ROI is visible from their numbers",
}


async def _meeting(session: AsyncSession, meeting_id: uuid.UUID):
    m, d, c = MEETINGS, DEALS, COMPANIES
    row = (await session.execute(
        select(m.c.id, m.c.scheduled_at, m.c.status, m.c.owner_user_id, d.c.company_id.label("deal_account"), m.c.company_id,
               d.c.assigned_to_id.label("deal_ae"), c.c.assigned_to_id.label("account_ae"))
        .select_from(m.outerjoin(d, d.c.id == m.c.deal_id).outerjoin(c, c.c.id == m.c.company_id))
        .where(m.c.id == meeting_id)
    )).first()  # fmt: skip
    if row is None:
        raise NotFound("Meeting not found.")
    return row


def _decider(row) -> uuid.UUID | None:
    return row.deal_ae or row.account_ae  # the calendar owner never decides whose meeting it is (Rakesh, 14 Nov)


def can_decide(actor: Actor, row) -> bool:
    """The meeting's AE decides; admins and the Head of Sales can too. View-as is read-only."""
    return not actor.impersonated_by and (actor.user_id == _decider(row) or actor.can("manage_plan"))


async def _first(session: AsyncSession, ctx: Context, meeting_id: uuid.UUID, account_id: uuid.UUID | None, since: datetime) -> FirstMeeting | None:
    if account_id is None:
        return None
    return next((f for f in await first_meetings.load(session, ctx, since, account_id) if f.meeting_id == meeting_id), None)


async def _vp_hint(session: AsyncSession, meeting_id: uuid.UUID) -> bool | None:
    row = (await session.execute(meeting_repo.base_query().where(meeting_repo.meetings.c.id == meeting_id))).first()
    if row is None:
        return None
    internal = await meeting_repo.internal_domains(session)
    people = meeting_repo.attendees_of(row, internal, await meeting_repo.prospect_lookup(session, [row]))
    theirs = [p for p in people if not p.internal]
    if not any(p.seniority for p in theirs):
        return None
    return any(p.seniority in ("exec", "vp") for p in theirs)


async def detail(session: AsyncSession, actor: Actor, ctx: Context, meeting_id: uuid.UUID, since: datetime) -> FirstMeetingDetail:
    row = await _meeting(session, meeting_id)
    first = await _first(session, ctx, meeting_id, row.company_id or row.deal_account, since)
    suggested = None
    if first and not first.motion:
        icp = await session.scalar(select(COMPANIES.c.icp_motion).where(COMPANIES.c.id == first.account.id))
        suggested = icp if ctx.settings.points_for(icp) is not None else None
    return FirstMeetingDetail(first_meeting=first, motions=ctx.settings.motions, can_decide=bool(first) and can_decide(actor, row), suggested_motion=suggested,
                              vp_attended_hint=await _vp_hint(session, meeting_id) if first else None)  # fmt: skip


async def decide(session: AsyncSession, actor: Actor, ctx: Context, meeting_id: uuid.UUID, body: QualificationIn, since: datetime) -> FirstMeeting:
    row = await _meeting(session, meeting_id)
    account_id = row.company_id or row.deal_account
    if await _first(session, ctx, meeting_id, account_id, since) is None:
        raise Unprocessable("Only an account's held first meeting is marked for the plan.")
    if not can_decide(actor, row):
        raise Forbidden("The meeting's AE marks it; admins and the Head of Sales can too.")
    checks = {key: bool(body.checks.get(key)) for key in CHECKS}
    if body.outcome == "qualified":
        if ctx.settings.points_for(body.motion) is None:
            raise Unprocessable("Pick the account's motion: " + ", ".join(m.key for m in ctx.settings.motions) + ".")
        if missing := [CHECK_LABELS[k] for k, ok in checks.items() if not ok]:
            raise Unprocessable("A qualified meeting needs all five: " + "; ".join(missing) + ".")
    await bind_actor(session, actor.user_id)
    record = await session.scalar(select(QualificationRecord).where(QualificationRecord.meeting_id == meeting_id))
    now = datetime.now(UTC)
    if record is None:
        record = QualificationRecord(id=uuid.uuid4(), meeting_id=meeting_id, decided_at=now)
        session.add(record)
    record.outcome, record.checks, record.note = body.outcome, checks, (body.note or "").strip() or None
    record.motion = body.motion if body.outcome == "qualified" else None
    record.decided_by_id, record.updated_at = actor.user_id, now
    if body.outcome == "qualified" and account_id:
        # The AE's call on the account's motion is a person's change: it stays, and is in the account's motion history (accounts/motion.py).
        company = await session.get(AccountRecord, account_id) if body.motion in account_motion.motions_for(workspace.SALES) else None
        if company is not None:
            await account_motion.set_motion(session, company, workspace.SALES, body.motion, actor.user_id, "Qualified at the first meeting")
    await session.commit()
    first = await _first(session, ctx, meeting_id, account_id, since)
    if first is None:  # pragma: no cover - the meeting was a first meeting a moment ago
        raise NotFound("Meeting not found.")
    return first

