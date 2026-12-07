"""Who is told what in Demand gen, and when. Every row is a bell and a row on My day (gtm/modules/demand_inbox.py), opens the item itself, and is not repeated: one per person per thing per day while it waits.

Raised as it happens: a budget request waiting, sent back, asked about or ready (marketing_budget), events that failed to send (platform_sends), an interested reply (email_replies), a pushed person and one sent back (lead_scoring).
Raised each morning by ``morning`` (09:15 IST, after the batch is built): leads waiting for a Not a fit decision, email replies waiting to be sorted, events ready to send, and on Mondays the gaps found by the weekly check.
Nothing here sends an email or messages anyone outside the CRM."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules import demand_inbox
from gtm.modules.email_replies.models import EmailReplyRecord as Reply
from gtm.modules.lead_scoring import access, review
from gtm.modules.platform_sends import feedback, service
from gtm.platform.identity import UserPermissionRecord, UserRecord

BASE = "/marketing/workflows"
IST = timedelta(hours=5, minutes=30)


async def admin_ids(session: AsyncSession) -> list[uuid.UUID]:
    """The marketing admins: the CEO by role, and everyone granted marketing_admin by name."""
    ceo = (await session.scalars(select(UserRecord.id).where(UserRecord.is_active.is_(True), UserRecord.role == "ceo"))).all()
    granted = (await session.scalars(select(UserPermissionRecord.user_id).join(UserRecord, UserRecord.id == UserPermissionRecord.user_id).where(UserPermissionRecord.capability == "marketing_admin", UserPermissionRecord.allowed.is_(True), UserRecord.is_active.is_(True)))).all()
    return list(dict.fromkeys([*granted, *ceo]))


async def ceo_ids(session: AsyncSession) -> list[uuid.UUID]:
    return list((await session.scalars(select(UserRecord.id).where(UserRecord.is_active.is_(True), UserRecord.role == "ceo"))).all())


async def people_for(session: AsyncSession, duty: str) -> list[uuid.UUID]:
    """The people named for a duty in Lead scoring's "Who decides", and the marketing admins (who may always do it)."""
    return list(dict.fromkeys([*(await access.named(session)).get(duty, []), *await admin_ids(session)]))


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


# ---- as it happens ----

async def budget_submitted(session: AsyncSession, request: Any, writer: str, now: datetime) -> None:
    await demand_inbox.tell(session, await admin_ids(session), kind="budget_waiting", title=f"Budget request waiting: {request.channel}, {request.month}", body=f"{writer} wants {request.channel} at {request.to_amount} (now {request.from_amount}).",
                            url=f"{BASE}/budget?request={request.id}&tab=to_review", key=f"budget:{request.id}:review:{now:%Y%m%d%H%M%S}")


async def budget_to_ceo(session: AsyncSession, request: Any, now: datetime) -> None:
    await demand_inbox.tell(session, await ceo_ids(session), kind="budget_waiting", title=f"Above the annual plan: {request.channel}, {request.month}", body="This request takes the year over the plan. Approve, reject or ask a question.",
                            url=f"{BASE}/budget?request={request.id}&tab=to_review", key=f"budget:{request.id}:ceo:{now:%Y%m%d%H%M%S}")


async def budget_writer(session: AsyncSession, request: Any, kind: str, title: str, body: str | None, now: datetime) -> None:
    await demand_inbox.tell(session, [request.created_by_id], kind=kind, title=title, body=body, url=f"{BASE}/budget?request={request.id}&tab=" + ("sent_back" if kind == "budget_sent_back" else "to_review"), key=f"budget:{request.id}:{kind}:{now:%Y%m%d%H%M%S}")


async def budget_ready(session: AsyncSession, request: Any, now: datetime) -> None:
    await demand_inbox.tell(session, await people_for(session, "budget_change"), kind="budget_ready", title=f"Change the budget: {request.channel} to {request.to_amount} for {request.month}", body="Change it in the ad platform yourself, then mark it done here.",
                            url=f"{BASE}/budget?request={request.id}&tab=ready_to_do", key=f"budget:{request.id}:ready")


async def events_failed(session: AsyncSession, platform: str, failed: int, now: datetime) -> None:
    if failed:
        await demand_inbox.tell(session, await people_for(session, "send"), kind="events_failed", title=f"{_plural(failed, 'event', 'events')} to {service.PLATFORMS[platform]} failed", body="They stay in Send to platforms with the reason, and Retry.",
                                url=f"{BASE}/send-to-platforms?platform={platform}", key=f"failed:{platform}:{now:%Y%m%d%H}")


async def interested_reply(session: AsyncSession, reply: Reply, workspace: str) -> None:
    if reply.state == "to_sort" and reply.label in ("interested", "meeting"):
        owner = [reply.owner_id] if reply.owner_id else await admin_ids(session)
        await demand_inbox.tell(session, owner, kind="interested_reply", title=f"Interested reply: {reply.from_email}, “{(reply.preview or '')[:70]}”", body="Make it a lead, or say why it is not.", url=f"{BASE}/lead-scoring?tab=replies", key=f"reply:{reply.id}", workspace=workspace)


# ---- each morning ----

async def morning(session: AsyncSession, now: datetime) -> dict[str, int]:
    """What is waiting on people, told once a day to the people it is waiting on. Returns how many were told, by kind."""
    day = f"{(now + IST):%Y%m%d}"
    out = {"not_a_fit": 0, "replies": 0, "send": 0, "gaps": 0}
    waiting = len(await review.waiting(session))
    if waiting:
        out["not_a_fit"] = await demand_inbox.tell(session, await people_for(session, "not_a_fit"), kind="not_a_fit_waiting", title=f"Review {_plural(waiting, 'lead', 'leads')} marked Not a fit", body="Confirm it, or overturn it with a reason.", url=f"{BASE}/lead-scoring?tab=not-a-fit", key=f"nf:{day}")
    rows = (await session.execute(select(Reply.owner_id, Reply.mailbox_kind, func.count()).where(Reply.state == "to_sort").group_by(Reply.owner_id, Reply.mailbox_kind))).all()
    for owner, mailbox, count in rows:
        if owner is None:
            continue
        out["replies"] += await demand_inbox.tell(session, [owner], kind="replies_to_sort", title=f"Sort {_plural(count, 'email reply', 'email replies')}", body="Make a lead, or say why it is not one.", url=f"{BASE}/lead-scoring?tab=replies", key=f"replies:{mailbox}:{day}", workspace="marketing" if mailbox in ("mass", "abm") else "sales")
    senders = await people_for(session, "send")
    for platform, counts in (await service.counts(session)).items():
        ready = counts.get("pending", 0)
        if ready:
            out["send"] += await demand_inbox.tell(session, senders, kind="events_to_send", title=f"Send {_plural(ready, 'event', 'events')} to {service.PLATFORMS[platform]}", body="Review the rows, untick any to hold back, then send.", url=f"{BASE}/send-to-platforms?platform={platform}", key=f"send:{platform}:{day}")
    if (now + IST).weekday() == 0:  # Monday: the check of the week before
        check = await feedback.report(session, now)
        for gap in check["gaps"]:
            out["gaps"] += await demand_inbox.tell(session, await people_for(session, "send"), kind="feedback_gap", title=gap["title"], body=gap["detail"], url="/marketing/workflows/data-health?tab=feedback", key=f"gap:{check['week_start']}:{gap['title']}")
    return out
