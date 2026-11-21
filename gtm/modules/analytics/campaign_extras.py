"""What sits around the Campaigns table (S-1.6): the strip of what waits on people, the meetings no campaign reply led to, and the campaigns the table leaves out. Display only: nothing here changes a count of touches."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.funnel_schemas import FunnelRow, FunnelStrip, NoCampaignMeeting, NoCampaignMeetings
from gtm.modules.analytics.journey_schemas import DraftsWaiting
from gtm.modules.analytics.journey_tables import accounts, drafts, enrollments, inboxes, meetings, step_runs, users
from gtm.modules.analytics.window import Window
from gtm.modules.sequences.vocabulary import MANUAL_TASK

# The test campaign is for trying the product: it is not shown, and not in the total.
HIDDEN_CAMPAIGNS = frozenset({"test", "test campaign"})


def hidden(name: str | None) -> bool:
    return (name or "").strip().lower() in HIDDEN_CAMPAIGNS


async def strip(session: AsyncSession, reps: list[uuid.UUID]) -> FunnelStrip:
    waiting = (await session.execute(
        select(enrollments.c.sender_id, users.c.name, func.count())
        .select_from(drafts.join(enrollments, enrollments.c.id == drafts.c.enrollment_id).outerjoin(users, users.c.id == enrollments.c.sender_id))
        .where(drafts.c.status == "draft", *([enrollments.c.sender_id.in_(reps)] if reps else [])).group_by(enrollments.c.sender_id, users.c.name)
    )).all()  # fmt: skip
    by_hand = await session.scalar(
        select(func.count()).select_from(step_runs.join(enrollments, enrollments.c.id == step_runs.c.enrollment_id)).where(step_runs.c.outcome == MANUAL_TASK, *([enrollments.c.sender_id.in_(reps)] if reps else []))
    )  # fmt: skip
    by_rep = sorted((DraftsWaiting(id=rep, name=name or "Unnamed", waiting=n) for rep, name, n in waiting if rep), key=lambda row: (-row.waiting, row.name))
    return FunnelStrip(drafts_waiting=sum(row.waiting for row in by_rep), drafts_by_rep=by_rep, inboxes=await session.scalar(select(func.count()).select_from(inboxes)) or 0, manual_linkedin=by_hand or 0)


async def no_campaign_ids(session: AsyncSession, window: Window, tied: set[uuid.UUID]) -> set[uuid.UUID]:
    """Meetings booked with prospects in the period that no campaign reply led to (the 60-day rule, or no reply at all)."""
    return set((await session.scalars(
        select(meetings.c.id).where(meetings.c.created_at >= window.start, meetings.c.created_at < window.end, meetings.c.is_internal.isnot(True), func.coalesce(meetings.c.status, "") != "cancelled")
    )).all()) - tied  # fmt: skip


async def no_campaign(session: AsyncSession, window: Window, tied: set[uuid.UUID]) -> FunnelRow:
    ids = await no_campaign_ids(session, window, tied)
    return FunnelRow(key="no_campaign", label="No campaign", detail=None, sent=0, replies=0, positive=0, negative=0, other=0, meetings=len(ids), meetings_at_account=0, dials=0, connected=0, uses_calls=False)


async def no_campaign_list(session: AsyncSession, window: Window, tied: set[uuid.UUID]) -> NoCampaignMeetings:
    """The meetings behind the No campaign number: the same ids, newest booking first."""
    ids = await no_campaign_ids(session, window, tied)
    rows = (await session.execute(
        select(meetings.c.id, meetings.c.title, meetings.c.scheduled_at, meetings.c.created_at, accounts.c.id.label("account_id"), accounts.c.name.label("account"))
        .select_from(meetings.outerjoin(accounts, accounts.c.id == meetings.c.company_id)).where(meetings.c.id.in_(ids)).order_by(meetings.c.created_at.desc())
    )).all() if ids else []  # fmt: skip
    return NoCampaignMeetings(total=len(rows), meetings=[NoCampaignMeeting(id=r.id, title=r.title, account=r.account, account_id=r.account_id, scheduled_at=r.scheduled_at, booked_at=r.created_at) for r in rows])
