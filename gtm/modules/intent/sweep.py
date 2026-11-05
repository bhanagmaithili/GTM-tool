"""The daily free sweep (spec 15.2): what changed on watched accounts, found without spending on AI.

Covers what the CRM can see itself: email clicks and replies, meetings logged and Recotap activity. Any change is stored
as a signal, passed to the next check, and makes the account due within a day. The job-board and news-feed scripts
are Studio tools the CRM has no way to call yet. Sales Navigator and Signado signals arrive with their own slice.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import String, Text, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord
from gtm.modules.intent.vocabulary import MINOR_EVENTS, MINOR_EVENTS_FLAG, SWEPT_SEGMENTS
from gtm.modules.mailboxes import privacy

_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("email_click_count"))
_activities = table(
    "activities", column("id", UUID), column("contact_id", UUID), column("source", String), column("content", Text), column("email_subject", String), column("metadata", JSONB), column("created_at"),
    column("type", String), column("medium", String), column("deal_id", UUID), column("email_from", String), column("email_to", Text), column("email_cc", Text), column("email_bcc", Text),
)  # fmt: skip
_meetings = table("meetings", column("id", UUID), column("company_id", UUID), column("title", String), column("is_internal"), column("created_at"), column("deal_id", UUID), column("attendees", JSONB))
_recotap = table("recotap_accounts", column("company_id", UUID), column("score"), column("last_account_date"))


def _signal(row: IntentWatchRecord, source: str, kind: str, detail: str, now: datetime) -> IntentSignalRecord:
    return IntentSignalRecord(
        domain=row.domain, deal_id=row.deal_id, sourcing_account_id=row.sourcing_account_id, source=source, polarity="positive", type=kind, detail=detail,
        date=now.date().isoformat(), strength="medium", is_trigger=False, created_at=now,
    )  # fmt: skip


async def run(session: AsyncSession, now: datetime) -> int:
    """Compare every watched account with what it looked like last time. The first sweep only records where things stand."""
    rows = list((await session.scalars(select(IntentWatchRecord).where(IntentWatchRecord.segment.in_(SWEPT_SEGMENTS), IntentWatchRecord.company_id.is_not(None)))).all())
    if not rows:
        return 0
    company_ids = {row.company_id for row in rows}
    clicks = dict((await session.execute(select(_contacts.c.company_id, func.coalesce(func.sum(_contacts.c.email_click_count), 0)).where(_contacts.c.company_id.in_(company_ids)).group_by(_contacts.c.company_id))).tuples().all())
    recotap = {
        found.company_id: found
        for found in (await session.execute(select(_recotap.c.company_id, func.max(_recotap.c.score).label("score"), func.max(_recotap.c.last_account_date).label("last")).where(_recotap.c.company_id.in_(company_ids)).group_by(_recotap.c.company_id))).all()
    }
    since = min((row.last_swept_at for row in rows if row.last_swept_at), default=None)
    replies: dict[uuid.UUID, list[Any]] = {}
    meetings: dict[uuid.UUID, list[Any]] = {}
    if since is not None:
        found_replies = await session.execute(
            select(_contacts.c.company_id, _activities.c.created_at, _activities.c.email_subject).join(_activities, _activities.c.contact_id == _contacts.c.id).where(
                _contacts.c.company_id.in_(company_ids), _activities.c.created_at > since,
                or_(_activities.c.source == "email_reply", _activities.c.metadata["event_type"].astext == "reply_received"),
                # A signal goes to the account's team: only mail and meetings clearly mapped to it (gtm.modules.mailboxes.privacy).
                privacy.emails_seen(_activities, privacy.NOBODY),
            )
        )  # fmt: skip
        for reply in found_replies.all():
            replies.setdefault(reply.company_id, []).append(reply)
        found_meetings = await session.execute(select(_meetings.c.company_id, _meetings.c.title, _meetings.c.created_at).where(_meetings.c.company_id.in_(company_ids), _meetings.c.created_at > since, _meetings.c.is_internal.is_not(True), privacy.meetings_seen(_meetings, privacy.NOBODY)))
        for meeting in found_meetings.all():
            meetings.setdefault(meeting.company_id, []).append(meeting)

    changed = 0
    for row in rows:
        state = dict(row.sweep_state or {})
        now_clicks = int(clicks.get(row.company_id, 0))
        seen = recotap.get(row.company_id)
        now_score = seen.score if seen else None
        now_visit = seen.last.isoformat() if seen and seen.last else None
        new: list[IntentSignalRecord] = []
        if row.last_swept_at is not None:
            if now_clicks > int(state.get("clicks", 0)):
                new.append(_signal(row, "crm_engagement", "email_click", f"{now_clicks - int(state.get('clicks', 0))} new email clicks", now))
            new.extend(_signal(row, "crm_engagement", "email_reply", f"Replied: {reply.email_subject or 'an email'}", now) for reply in replies.get(row.company_id, []) if reply.created_at > row.last_swept_at)
            new.extend(_signal(row, "crm_engagement", "meeting", f"Meeting logged: {meeting.title or 'untitled'}", now) for meeting in meetings.get(row.company_id, []) if meeting.created_at > row.last_swept_at)
            if now_visit and now_visit != state.get("recotap_visit"):
                new.append(_signal(row, "recotap", "visit", f"Recotap activity on {now_visit[:10]}, score {now_score if now_score is not None else 'not scored'}", now))
        row.sweep_state, row.last_swept_at = {"clicks": now_clicks, "recotap_visit": now_visit}, now
        if new:
            session.add_all(new)
            changed += 1
            # A click or a Recotap visit flags only while MINOR_EVENTS_FLAG says so. Clients aren't swept (spec 15.1).
            flagging = [signal for signal in new if MINOR_EVENTS_FLAG or signal.type not in MINOR_EVENTS]
            if flagging and not row.trigger_reason:
                row.trigger_reason, row.triggered_at = flagging[0].source, now
    await session.commit()
    return changed
