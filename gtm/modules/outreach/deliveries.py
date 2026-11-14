"""What went out, what's waiting and what needs the rep, across every channel (spec 40.3 and 40.11)."""
from __future__ import annotations

import uuid
from datetime import date as Date, datetime, time, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import gone
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send import loop_view as linkedin_loop, states as linkedin_states, tags as linkedin_tags
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord
from gtm.modules.linkedin_send.vocabulary import current_note
from gtm.modules.outreach import delivery, fit_accounts, fit_hold, inbox_limits
from gtm.modules.outreach.catchup import GO_LIVE
from gtm.modules.outreach.delivery_schemas import ContactDeliveries, Deliveries, DeliveryCounts, DeliveryItem, EmailLine, StepAttempt, StepDelivery
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord, SendAttemptRecord
from gtm.modules.outreach.vocabulary import CHANNEL_LABELS, EMAIL_CHANNELS, LINKEDIN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, timing
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_d, _e, _q, _t = OutreachDraftRecord, EnrollmentRecord, LinkedInSendItemRecord, delivery.tasks
_LIVE_DAY_ENDS = GO_LIVE + timedelta(hours=18)
_RESULT_WORDS = {
    "sent": "Sent", "already_connected": "Already connected", "not_connected": "Not connected", "profile_not_found": "Profile not found", "skipped_by_rep": "Send wasn't clicked", "limit_reached": "Limit reached", "blocked": "LinkedIn stopped it", "failed": "Didn't go",
}  # fmt: skip


def may_choose_rep(actor: Actor) -> bool:
    return actor.is_admin or actor.role == "sales_head"


def _whose(actor: Actor, rep_id: uuid.UUID | None) -> uuid.UUID:
    if rep_id and rep_id != actor.user_id and not may_choose_rep(actor):
        raise Forbidden("You can see your own sends here.")
    return rep_id or actor.user_id


async def _latest_items(session: AsyncSession, draft_ids: list[uuid.UUID]) -> dict[uuid.UUID, LinkedInSendItemRecord]:
    if not draft_ids:
        return {}
    rows = (await session.scalars(select(_q).where(_q.draft_id.in_(draft_ids), _q.status != "cancelled").order_by(_q.approved_at))).all()
    return {row.draft_id: row for row in rows}


SEND_NOW_CODES = ("send_now", "send_now_after_hours")
CANCELLED = "Cancelled: nothing was sent."


def _still_theirs(reason_code: Any, enrollment_status: Any) -> Any:
    """A step held back (Not a fit, a finance title, a deleted account) is the rep's to deal with while its campaign is running. Once they pause it
    or it ends, there's nothing left to sort out, so it leaves What went out and Up next; resuming brings it back (5 Nov 2026)."""
    return or_(reason_code.is_distinct_from(fit_hold.CODE), enrollment_status.in_(("active", "queued")))


def _reason(draft: OutreachDraftRecord, state: str) -> str | None:
    if state == delivery.BOUNCED:
        return "Bounced. Validate the email before trying again."
    # One state per row (5 Nov 2026): a step that's over says only how it ended, and "Going now" needs a Send now still standing.
    if state == delivery.SKIPPED:
        return draft.reason_text if draft.delivery_state == delivery.SKIPPED else CANCELLED if draft.status == "discarded" else None
    stored = fit_hold.current(draft.reason_text)
    if draft.reason_code in SEND_NOW_CODES and draft.send_now_at is None and state not in (delivery.SENT, delivery.DONE_BY_HAND):
        stored = None
    return stored or (current_note(draft.send_note) if state in (delivery.QUEUED, delivery.RETRYING) else None) or (draft.error if state == delivery.NEEDS_YOU else None)


def _when(draft: OutreachDraftRecord, item: LinkedInSendItemRecord | None, state: str) -> datetime | None:
    if state in (delivery.SENT, delivery.DONE_BY_HAND, delivery.BOUNCED):
        return draft.sent_at or (item.sent_at if item is not None else None) or draft.updated_at
    return draft.next_attempt_at or draft.scheduled_for


def _go_live(moment: datetime | None) -> bool:
    return moment is not None and GO_LIVE <= moment < _LIVE_DAY_ENDS


async def _steps(session: AsyncSession, rep: uuid.UUID, start: datetime, end: datetime, tz: Any) -> list[DeliveryItem]:
    went = and_(_d.sent_at >= start, _d.sent_at < end)
    rows = (await session.execute(
        select(_d, _e, ProspectRecord, AccountRecord.name, OutreachInboxRecord.email).join(_e, _e.id == _d.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).join(ProspectRecord, ProspectRecord.id == _d.contact_id)
        .outerjoin(AccountRecord, AccountRecord.id == _d.account_company_id).outerjoin(OutreachInboxRecord, OutreachInboxRecord.id == _d.outreach_inbox_id)
        .where(_e.sender_id == rep, workspace.mine(_e.workspace), gone.not_gone(_e.contact_id), SequenceRecord.reviewed.is_(True), _still_theirs(_d.reason_code, _e.status), or_(_d.status.in_(("approved", "scheduled", "failed")), _d.delivery_state == delivery.NEEDS_YOU, went))
    )).all()  # fmt: skip
    items = await _latest_items(session, [row[0].id for row in rows])
    running = rep in await linkedin_states.running_reps(session, [rep], utc_now_naive())
    tags = await linkedin_tags.for_drafts(session, [row[0] for row in rows])
    loops = await linkedin_loop.for_drafts(session, [row[0] for row in rows])
    out = []
    for draft, _enrollment, contact, account, inbox in rows:
        item = items.get(draft.id)
        state = delivery.of_draft(draft, item)
        if state in (delivery.NEEDS_REVIEW, delivery.SKIPPED) or (state == delivery.NEEDS_YOU and draft.reason_code == fit_hold.CODE and fit_hold.is_account_level(draft.reason_text)):
            continue  # A Not a fit account has one card of its own (fit_accounts), not one for each step.
        linkedin = draft.channel in LINKEDIN_CHANNELS
        link_state, clicked, confirmed = linkedin_states.state_of(draft) if linkedin else (None, None, None)
        out.append(DeliveryItem(linkedin_state=link_state, watchtower_tag=tags.get(draft.id), loop=loops.get(draft.id), linkedin_clicked_at=clicked, linkedin_confirmed_at=confirmed, linkedin_running=linkedin and running,
            linkedin_thread_url=contact.linkedin_thread_url if linkedin and draft.channel != "linkedin_connect" and contact.linkedin_thread_rep_id == rep else None,
            kind="step", id=draft.id, contact_id=contact.id, enrollment_id=draft.enrollment_id, account_id=contact.company_id, name=contact.name or "Someone", account=account, channel=draft.channel, channel_label=CHANNEL_LABELS.get(draft.channel, draft.channel), state=state, reason=_reason(draft, state), reason_code=draft.reason_code, at=_when(draft, item, state), next_attempt_at=draft.next_attempt_at,
            attempt=(item.attempts if item is not None else 0) if linkedin else draft.send_attempts, attempts_max=delivery.MAX_ATTEMPTS, inbox_email=inbox, subject=draft.subject, body=draft.body, email=contact.email, linkedin_url=contact.linkedin_url, timezone=_enrollment.timezone or contact.timezone,
            from_go_live=state == delivery.NEEDS_YOU and _go_live(draft.approved_at), earlier=state == delivery.NEEDS_YOU and draft.updated_at < start,
        ))  # fmt: skip
    return out


async def _tasks(session: AsyncSession, rep: uuid.UUID, start: datetime, end: datetime) -> list[DeliveryItem]:
    """Manual tasks: done today, or closed and waiting on the rep to say whether it went. A step whose words are on the card isn't listed twice."""
    has_words = select(_d.id).where(_d.run_id == RunRecord.id, _d.status != "draft").exists()
    rows = (await session.execute(
        select(_t.c.id, _t.c.status, _t.c.title, _t.c.completed_at, _t.c.updated_at, _t.c.delivery_state, _t.c.reason_code, _t.c.reason_text, RunRecord.kind, ProspectRecord, AccountRecord.name, _t.c.enrollment_id).select_from(_t)
        .join(RunRecord, and_(RunRecord.enrollment_id == _t.c.enrollment_id, RunRecord.step_id == _t.c.step_id)).join(_e, _e.id == _t.c.enrollment_id).join(ProspectRecord, ProspectRecord.id == _e.contact_id).outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
        .where(_t.c.assigned_to_id == rep, workspace.mine(_e.workspace), gone.not_gone(_e.contact_id), _still_theirs(_t.c.reason_code, _e.status), _t.c.source == "cadence", RunRecord.kind.in_(("linkedin", "call")), or_(_t.c.delivery_state == delivery.NEEDS_YOU, and_(_t.c.status == "completed", _t.c.completed_at >= start, _t.c.completed_at < end)), ~has_words)
    )).all()  # fmt: skip
    out = []
    for task_id, _status, _title, completed, updated, stored, code, words, kind, contact, account, enrollment_id in rows:
        state = stored or delivery.DONE_BY_HAND
        if state == delivery.SKIPPED or (state == delivery.NEEDS_YOU and code == fit_hold.CODE and fit_hold.is_account_level(words)):
            continue
        out.append(DeliveryItem(
            kind="task", id=task_id, contact_id=contact.id, enrollment_id=enrollment_id, account_id=contact.company_id, name=contact.name or "Someone", account=account, channel="call_task" if kind == "call" else "linkedin_task", channel_label="Call" if kind == "call" else "LinkedIn", state=state, reason=fit_hold.current(words), reason_code=code, at=completed or updated, email=contact.email, linkedin_url=contact.linkedin_url, timezone=contact.timezone,
            from_go_live=state == delivery.NEEDS_YOU and _go_live(completed or updated), earlier=state == delivery.NEEDS_YOU and (completed or updated) < start,
        ))  # fmt: skip
    return out


async def _email_lines(session: AsyncSession, rep: uuid.UUID, now: datetime) -> tuple[list[EmailLine], bool]:
    conf = await engine.settings(session)
    outreach, today = outreach_settings(conf), await inbox_limits.days_for(session, conf, now, [rep])
    inboxes = (await session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep))).all()
    nexts = dict((await session.execute(select(_d.outreach_inbox_id, func.min(_d.scheduled_for)).where(_d.status == "scheduled", _d.channel.in_(EMAIL_CHANNELS), _d.outreach_inbox_id.in_([inbox.id for inbox in inboxes])).group_by(_d.outreach_inbox_id))).tuples().all()) if inboxes else {}
    lines, able = [], False
    for inbox in inboxes:
        cap = inbox_limits.cap_today(inbox, outreach, now)
        able = able or cap > 0
        if cap > 0:
            automatic, by_hand = inbox_limits.sent_on(inbox, today)
            lines.append(EmailLine(email=inbox.email, sent=automatic + by_hand, cap=cap, next_at=nexts.get(inbox.id)))
    return lines, not able


def _day(on: Date | None, tz_name: str | None, now: datetime) -> tuple[datetime, datetime]:
    zone = timing.zone(tz_name)
    start = datetime.combine(on, time(0), tzinfo=zone).astimezone(timing.UTC).replace(tzinfo=None) if on else timing.day_start(now, zone)
    return start, start + timedelta(days=1)


def _ordered(items: list[DeliveryItem]) -> list[DeliveryItem]:
    went = [item for item in items if item.state in (delivery.SENT, delivery.DONE_BY_HAND, delivery.BOUNCED)]
    rest = [item for item in items if item not in went]
    return sorted(rest, key=lambda item: (item.state != delivery.NEEDS_YOU, item.at is None, item.at or datetime.max.replace(tzinfo=timing.UTC))) + sorted(went, key=lambda item: item.at or datetime.min.replace(tzinfo=timing.UTC), reverse=True)


async def build(session: AsyncSession, actor: Actor, rep_id: uuid.UUID | None, tz_name: str | None, on: Date | None, state: str | None, now: datetime) -> Deliveries:
    rep = _whose(actor, rep_id)
    person = await session.get(UserRecord, rep)
    if person is None:
        raise NotFound("That person doesn't exist.")
    start, end = _day(on, tz_name, now)
    items = _ordered([*await _steps(session, rep, start, end, tz_name), *await _tasks(session, rep, start, end)])
    counts = DeliveryCounts(
        sent=sum(item.state in (delivery.SENT, delivery.DONE_BY_HAND, delivery.BOUNCED) for item in items), queued=sum(item.state in (delivery.QUEUED, delivery.SENDING) for item in items),
        retrying=sum(item.state == delivery.RETRYING for item in items), needs_you=sum(item.state == delivery.NEEDS_YOU for item in items),
    )  # fmt: skip
    lines, no_inbox = await _email_lines(session, rep, now)
    return Deliveries(rep=PersonRef(id=person.id, name=person.name), can_choose_rep=may_choose_rep(actor), counts=counts, fit_accounts=await fit_accounts.for_rep(session, rep, now), items=[item for item in items if not state or item.state == state], email_lines=lines, no_inbox=no_inbox)


async def for_contact(session: AsyncSession, contact_id: uuid.UUID) -> ContactDeliveries:
    """Every step that's been approved for this person, and every try at it, for their Outreach tab."""
    drafts = (await session.scalars(select(_d).where(_d.contact_id == contact_id, or_(_d.approved_at.is_not(None), _d.status.in_(("sent", "failed")))).order_by(_d.approved_at.desc().nulls_last()).limit(30))).all()
    ids = [draft.id for draft in drafts]
    items = await _latest_items(session, ids)
    attempts = (await session.scalars(select(SendAttemptRecord).where(SendAttemptRecord.step_id.in_(ids)).order_by(SendAttemptRecord.started_at))).all() if ids else []
    by_step: dict[uuid.UUID, list[StepAttempt]] = {}
    for one in attempts:
        by_step.setdefault(one.step_id, []).append(StepAttempt(attempt_no=one.attempt_no, started_at=one.started_at, finished_at=one.finished_at, result=_RESULT_WORDS.get(one.result, one.result), reason=one.reason_text, client=one.client, inbox_email=one.inbox_email))
    senders = dict((await session.execute(select(_e.id, _e.sender_id).where(_e.id.in_({draft.enrollment_id for draft in drafts})))).tuples().all()) if drafts else {}
    running = await linkedin_states.running_reps(session, senders.values(), utc_now_naive())
    tags = await linkedin_tags.for_drafts(session, drafts)
    loops = await linkedin_loop.for_drafts(session, drafts)
    steps = []
    for draft in drafts:
        item = items.get(draft.id)
        state = delivery.of_draft(draft, item)
        link_state, clicked, confirmed = linkedin_states.state_of(draft) if draft.channel in LINKEDIN_CHANNELS else (None, None, None)
        steps.append(StepDelivery(linkedin_state=link_state, watchtower_tag=tags.get(draft.id), loop=loops.get(draft.id), linkedin_clicked_at=clicked, linkedin_confirmed_at=confirmed, linkedin_running=senders.get(draft.enrollment_id) in running, id=draft.id, channel=draft.channel, channel_label=CHANNEL_LABELS.get(draft.channel, draft.channel), step_index=draft.step_index, state=state, reason=_reason(draft, state), reason_code=draft.reason_code, at=_when(draft, item, state), next_attempt_at=draft.next_attempt_at, attempts=by_step.get(draft.id, [])))
    return ContactDeliveries(steps=steps)
