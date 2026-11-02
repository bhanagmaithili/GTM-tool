"""Who hears what: the people on the "Feedback received" rule when it comes in, approvers when it needs them, and whoever raised it when it's live.

Pausing a rule stops both its bell and its email. The caller commits, so a message can't outlive what caused it.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.feedback import access
from gtm.modules.feedback.models import FeedbackRecord
from gtm.modules.feedback.vocabulary import ROADMAP
from gtm.modules.inbox.service import NOTIFICATIONS
from gtm.modules.notifications import events, service as notifications
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSettingsRecord
from gtm.modules.notifications.settings import clean_emails
from gtm.modules.notifications.vocabulary import FEEDBACK_LIVE, FEEDBACK_NEEDS_YOU, FEEDBACK_RECEIVED
from gtm.platform.identity import UserRecord

RECEIVED_RULE = "feedback_received"
NEEDS_YOU_RULE = "feedback_needs_you"
BELL_RECEIVED = "feedback_received"
BELL_NEEDS_YOU = "feedback_needs_you"
PAGE_PATH = "/feedback"
READY_PATH = "/feedback?tab=ready"
_PREVIEW = 300
_ROADMAP_SHOWN = 20


def words_of(row: FeedbackRecord) -> str:
    return (row.text or row.transcript or "A voice note.")[:_PREVIEW]


async def _rule_on(session: AsyncSession, key: str) -> bool:
    return bool(await session.scalar(select(NotificationRuleRecord.enabled).where(NotificationRuleRecord.key == key)))


def _bell(session: AsyncSession, user_id: uuid.UUID, kind: str, title: str, body: str, url: str, now: datetime, feedback_id: uuid.UUID | None = None):
    payload = {"url": url, **({"feedback_id": str(feedback_id)} if feedback_id else {})}
    return session.execute(NOTIFICATIONS.insert().values(id=uuid.uuid4(), user_id=user_id, type=kind, title=title[:300], body=body, action_payload=payload, created_at=now, updated_at=now))


async def received(session: AsyncSession, row: FeedbackRecord, person: str, now: datetime) -> None:
    """The rule's people: a bell for each with an account, and the rule's email."""
    rule = await session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == RECEIVED_RULE))
    if rule is None or not rule.enabled:
        return
    said = "\n\n".join(part for part in (row.text, "Voice note: listen to it on the page. The words will be there in a minute or two." if row.audio_id else None) if part)
    emails = clean_emails((rule.recipients or {}).get("emails"))
    people = (await session.scalars(select(UserRecord.id).where(func.lower(UserRecord.email).in_(emails), UserRecord.is_active.is_(True)))).all() if emails else []
    for user_id in people:
        await _bell(session, user_id, BELL_RECEIVED, f"Feedback from {person}", (row.text or "A voice note.")[:_PREVIEW], PAGE_PATH, now)
    await notifications.emit(session, FEEDBACK_RECEIVED, {"dedupe": f"feedback:{row.id}", "tokens": {"person": person, "page": events.crm_url(row.page) if row.page.startswith("/") else row.page, "words": said, "url": events.crm_url(PAGE_PATH)}}, now)


async def needs_you(session: AsyncSession, row: FeedbackRecord, heading: str, why: str, now: datetime) -> None:
    """Each approver, by bell and email: approvals to give, and work that's stopped to ask something."""
    if not await _rule_on(session, NEEDS_YOU_RULE):
        return
    for user_id in await access.approver_ids(session):
        person = await events.person_of(session, user_id)
        if person is None:
            continue
        await _bell(session, user_id, BELL_NEEDS_YOU, f"Feedback needs you: {heading}", why, READY_PATH, now, row.id)
        await notifications.emit(session, FEEDBACK_NEEDS_YOU, {
            "owner": {**person, "why": "You approve feedback."}, "dedupe": f"needs-you:{row.id}:{user_id}:{now:%Y%m%d%H%M%S}",
            "tokens": {"title": heading, "why": why, "words": words_of(row), "solution": row.proposed_solution, "url": events.crm_url(READY_PATH)},
        }, now)  # fmt: skip


async def settled(session: AsyncSession, feedback_id: uuid.UUID, now: datetime) -> None:
    """An approver has answered, so nobody still needs to look. An email that's gone has gone."""
    n = NOTIFICATIONS.c
    await session.execute(update(NOTIFICATIONS).where(n.type == BELL_NEEDS_YOU, n.action_payload["feedback_id"].astext == str(feedback_id), n.dismissed_at.is_(None)).values(dismissed_at=now, updated_at=now))


async def live(session: AsyncSession, row: FeedbackRecord, heading: str, now: datetime) -> int:
    """Everyone who raised it, once each, however many times they did. Someone who's left isn't told, and nor does it go to a fallback list."""
    folded = (await session.scalars(select(FeedbackRecord.sender_id).where(FeedbackRecord.duplicate_of_id == row.id))).all()
    raisers = {user_id for user_id in (row.sender_id, *folded) if user_id}
    sent = 0
    for user_id in sorted(raisers, key=str):
        person = await events.person_of(session, user_id)
        if person is None:
            continue
        sent += await notifications.emit(session, FEEDBACK_LIVE, {
            "owner": {**person, "why": "You raised this."}, "dedupe": f"live:{row.id}:{user_id}",
            "tokens": {"title": heading, "words": words_of(row), "what_changed": row.what_changed, "where": row.where_to_check, "url": events.crm_url(row.where_to_check) if (row.where_to_check or "").startswith("/") else events.crm_url("/")},
        }, now)  # fmt: skip
    return sent


async def roadmap(session: AsyncSession, rule: NotificationRuleRecord, settings: NotificationSettingsRecord, day: str, now: datetime) -> int:
    """Weekly, to approvers: what's on the roadmap to pick from. Nothing on it, no email."""
    from gtm.modules.feedback.board import heading_of

    rows = (await session.scalars(select(FeedbackRecord).where(FeedbackRecord.stage == ROADMAP).order_by(FeedbackRecord.created_at))).all()
    if not rows:
        return 0
    titles = "\n".join(f"- {heading_of(row)}" for row in rows[:_ROADMAP_SHOWN])
    fired = 0
    for user_id in await access.approver_ids(session):
        person = await events.person_of(session, user_id)
        if person is not None:
            fired += await notifications.fire(session, rule, {"owner": {**person, "why": "You approve feedback."}, "dedupe": f"feedback-roadmap:{day}:{user_id}", "tokens": {"count": str(len(rows)), "titles": titles, "url": events.crm_url("/feedback?tab=roadmap")}}, settings, now)
    return fired
