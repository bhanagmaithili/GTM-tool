"""Watchtower 0.3.9 doesn't send: the rep pastes and clicks, and it confirms from their own screen (Rakesh, 5 Nov).

Three things it reports, each matched only to a person already in the CRM and by their LinkedIn address; everyone else is dropped before
anything is written and only counted:

* observed: the Pending flip on the rep's profile tab, a confirmed Mark sent for that rep's open connect step.
* sweep-sent: the rep's Sent invitations page. Presence means pending, so confirm; absence proves nothing.
* monitor: the rep's own 1:1 conversations. Where the person is a prospect, the conversation's address is kept so Open link lands in it, and
  a message the rep sent since opening it clears the open message step. Message text is never logged. A reply (a received message) is kept as the prospect's reply only when the conversation is matched by exact address
  (replies_in.py, R20, 14 Nov); a match by name alone keeps nothing.
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, time, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import held_text, intake_log, loop_mark, backfill, confirmations, seen as reads, conversation as conversation_messages, events, labels, queue, settings as send_settings, suggestions, verify
from gtm.modules.linkedin_send.matcher import MAX_SUGGESTED, Matcher
from gtm.modules.linkedin_send.intake_log import Row, text, thread_shape, verdict_of
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord
from gtm.modules.linkedin_send.read_schemas import MonitorConversation, WaitingNow, ConnectionRow, ConnectionsBody, ConnectionsResult, MonitorBody, MonitorResult, ObservedBody, ObservedEvent, ObservedResult, SweepBody, SweepResult
from gtm.modules.outreach import delivery, fit_hold, linkedin_rules, linkedin_touch
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.watchtower.matching import person_key, when

log = logging.getLogger(__name__)

_d = OutreachDraftRecord
OPEN_STATES = ("checking", "draft", "held", "approved")
CHANNELS = {"connect": ("linkedin_connect",), "message": ("linkedin_message", "reply_linkedin")}
_THREAD = re.compile(r"^https://www\.linkedin\.com/messaging/thread/[A-Za-z0-9_=%+-]{3,200}/?$")
SEEN_PENDING = "Sent on LinkedIn, seen pending by Watchtower"


async def waiting_now(session: AsyncSession, rep_id: uuid.UUID) -> WaitingNow:
    """How many of the rep's LinkedIn steps are still waiting on Watchtower, by kind, as the catch-up card counts them."""
    from gtm.modules.linkedin_send import catch_up

    await session.flush()
    items = (await catch_up.open_steps(session, rep_id)).items
    return WaitingNow(connect=sum(1 for item in items if item.channel == "connect"), message=sum(1 for item in items if item.channel == "message"))


async def heard(session: AsyncSession, rep_id: uuid.UUID, now: datetime) -> LinkedInSendRepRecord:
    """Any call from the rep's Watchtower: it's running."""
    rep = await send_settings.rep_of(session, rep_id)
    rep.watchtower_seen_at = now
    return rep


def client_of(rep: LinkedInSendRepRecord) -> str | None:
    return rep.watchtower_version or rep.last_client


async def _open_step(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, kind: str) -> OutreachDraftRecord | None:
    return await session.scalar(
        select(_d).join(EnrollmentRecord, EnrollmentRecord.id == _d.enrollment_id)
        .where(_d.contact_id == contact_id, _d.channel.in_(CHANNELS[kind]), _d.status.in_(OPEN_STATES), EnrollmentRecord.sender_id == rep_id)
        .order_by(_d.step_index.asc().nulls_last(), _d.created_at).limit(1).with_for_update(of=_d)
    )  # fmt: skip


async def sent_since_step(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, conversation: MonitorConversation, now: datetime) -> datetime | None:
    """When a message the rep sent, read from the thread itself, was sent on or after the day their earliest open message step was made (12:00 that day, never in the future).
    A message with no readable day, or from before the step was made, is not it."""
    step = await _open_step(session, rep_id, contact_id, "message")
    if step is None or step.created_at is None:
        return None
    days = [labels.day_of(message.sent_label, when(conversation.observed_at, now)) for message in conversation.messages if (message.direction or "").lower() == "sent" and (message.text or "").strip()]
    good = sorted(day for day in days if day is not None and step.created_at.date() <= day <= now.date())
    return min(datetime.combine(good[0], time(12)), now) if good else None


async def confirm_step(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, kind: str, source: str, seen: datetime, now: datetime) -> bool:
    """The rep's earliest open connect or message step with this person is done, as if they'd pressed Mark sent and Watchtower had found it."""
    draft = await _open_step(session, rep_id, contact_id, kind)
    if draft is None or await fit_hold.note_of(session, draft.enrollment_id):
        return False  # Nothing open, or held for Not a fit or a rejection: nothing goes to them.
    return await confirm_draft(session, draft, rep_id, contact_id, kind, source, seen, now)


async def confirm_draft(session: AsyncSession, draft: OutreachDraftRecord, rep_id: uuid.UUID, contact_id: uuid.UUID, kind: str, source: str, seen: datetime, now: datetime, *, counted_as: uuid.UUID | None = None, count: bool = True) -> bool:
    """This step is done from what Watchtower saw: through its Mark-sent check when it has one, else as if the rep had pressed Mark sent and it had found it."""
    check = await session.scalar(select(verify.VerifyCheckRecord).where(verify.VerifyCheckRecord.draft_id == draft.id, verify.VerifyCheckRecord.status == verify.CHECKING).limit(1))
    if check is not None:
        await verify.confirm(session, check, draft, rep_id, seen, now, source, counted_as=counted_as, count=count)
        return True
    await queue.cancel_for_draft(session, draft.id, now)
    await linkedin_touch.record_sent(session, draft, rep_id, seen, via="watchtower", content=SEEN_PENDING if kind == "connect" else verify.SEEN_TEXT, extra={"marked": source}, counted_as=counted_as, count=count)
    delivery.mark(draft, delivery.DONE_BY_HAND, None, None, now)
    draft.linkedin_confirmed_at = now
    confirmations.add(session, rep_id, contact_id, kind, source, now)
    await loop_mark.confirmed(session, draft.id, now)
    return True


async def observed(session: AsyncSession, rep_id: uuid.UUID, body: ObservedBody, now: datetime) -> ObservedResult:
    """Never answers 500 (13 Nov): an event the CRM cannot handle is logged, counted as ignored and left out, and the rest of the post goes on, so Watchtower does not keep the whole post and retry it."""
    rep = await heard(session, rep_id, now)
    matcher = Matcher(session, rep_id)
    try:
        async with session.begin_nested():
            await matcher.prime([event.linkedin_url for event in body.events if event.kind == "connect_pending"] + [event.public_url for event in body.events if event.public_url])
    except Exception:  # noqa: BLE001
        log.exception("couldn't prime the matcher for an observed post")
    result = ObservedResult(received=len(body.events))
    logged: list[Row] = []
    seen_in_post: set[uuid.UUID] = set()
    for event in body.events:
        payload = {"name": text(event.person_name), "address": text(event.linkedin_url), "headline": text(event.headline), "kind": text(event.kind), "observed_at": text(event.observed_at)}
        try:
            async with session.begin_nested():
                await _one_observed(session, rep, rep_id, matcher, event, payload, logged, seen_in_post, result, now)
        except Exception:  # noqa: BLE001
            log.exception("couldn't take in one observed event (%s)", payload.get("kind"))
            result.ignored += 1
            logged.append(Row(payload, intake_log.IGNORED, "error", None, "invite"))
    result.waiting_now = await waiting_now(session, rep_id)
    try:
        async with session.begin_nested():
            await intake_log.record(session, rep_id, client_of(rep), "observed", logged)
    except Exception:  # noqa: BLE001
        log.exception("couldn't log an observed post")
    await session.commit()
    return result


async def _one_observed(session: AsyncSession, rep: LinkedInSendRepRecord, rep_id: uuid.UUID, matcher: Matcher, event: ObservedEvent, payload: dict, logged: list[Row], seen_in_post: set[uuid.UUID], result: ObservedResult, now: datetime) -> None:
    if event.public_url and event.linkedin_url:  # a Sales Navigator lead seen with the person's public address: learn the pair so the lead address matches from now on (13 Nov)
        await matcher.learn_lead(event.linkedin_url, event.public_url, now)
    found = await matcher.find(event.linkedin_url, event.person_name, event.headline, seen=reads.INVITE, seen_on=when(event.observed_at, now).date()) if event.kind == "connect_pending" else None
    if event.kind != "connect_pending":
        logged.append(Row(payload, intake_log.IGNORED, f"kind_{(event.kind or 'none')[:30]}", None, "invite"))
    else:
        logged.append(Row(payload, *verdict_of(found, matcher.reason, seen_in_post), found, "invite"))
    if found is None:
        result.ignored += 1
        return
    await reads.note(session, rep_id, found, reads.INVITE, when(event.observed_at, now).date(), "observed", now)
    if await confirm_step(session, rep_id, found, "connect", "observed", when(event.observed_at, now), now):
        result.confirmed += 1
    else:
        # Pending on the page, and the CRM has no open step for it: the rep sent it by hand from the profile (13 Nov). A touch on the day it was seen, once, as the Sent invitations read does.
        await backfill.touch(session, rep, found, "connect", when(event.observed_at, now).date(), backfill.key_of(rep_id, found, "invite", None), now)


async def sweep(session: AsyncSession, rep_id: uuid.UUID, body: SweepBody, now: datetime) -> SweepResult:
    """Only the time and the counts are kept of the list itself."""
    if (body.source or "") == "connections" or (body.which or "") == "connections":  # a Connections read sent here: the same as the route made for it
        done = await connections(session, rep_id, ConnectionsBody(read_at=body.read_at, total=body.total, read_count=body.read_count, source=body.source, connections=[
            ConnectionRow(linkedin_url=invite.linkedin_url, person_name=invite.person_name, headline=invite.headline, connected_label=invite.connected_label) for invite in body.invites]), now)  # fmt: skip
        return SweepResult(received=done.received, confirmed=done.confirmed, matched=done.matched, dropped=done.dropped, ignored=done.dropped, waiting_now=done.waiting_now)
    rep = await heard(session, rep_id, now)
    read_at = when(body.read_at, now)
    rep.sweep_last_at, rep.sweep_total, rep.sweep_read_count, rep.sweep_received = read_at, body.total, body.read_count, len(body.invites)
    matcher = Matcher(session, rep_id)
    await matcher.prime([invite.linkedin_url for invite in body.invites])
    result = SweepResult(received=len(body.invites))
    logged: list[Row] = []
    seen_in_post: set[uuid.UUID] = set()
    for invite in body.invites:
        found = await matcher.find(invite.linkedin_url, invite.person_name, invite.headline, seen=reads.INVITE, seen_on=(read_at - timedelta(days=invite.sent_days_ago)).date() if invite.sent_days_ago is not None else read_at.date())
        logged.append(Row({"name": text(invite.person_name), "address": text(invite.linkedin_url), "headline": text(invite.headline), "label": text(invite.connected_label), "sent_days_ago": invite.sent_days_ago}, *verdict_of(found, matcher.reason, seen_in_post), found, "invite"))
        if found is None:
            result.ignored += 1
            result.dropped += 1
            continue
        result.matched += 1
        await reads.note(session, rep_id, found, reads.INVITE, (read_at - timedelta(days=invite.sent_days_ago)).date() if invite.sent_days_ago is not None else None, "sweep", now)
        if await confirm_step(session, rep_id, found, "connect", "sweep", read_at, now):
            result.confirmed += 1
        else:
            # Pending on LinkedIn, and the CRM has no open step for it: the rep sent it by hand. A touch on the day it was sent, once.
            day = (read_at - timedelta(days=invite.sent_days_ago)).date() if invite.sent_days_ago is not None else None
            await backfill.touch(session, rep, found, "connect", day, backfill.key_of(rep_id, found, "invite", None), now)
            result.ignored += 1
    rep.sweep_matched, rep.sweep_dropped = result.matched, result.dropped
    result.waiting_now = await waiting_now(session, rep_id)
    await intake_log.record(session, rep_id, client_of(rep), "sweep_sent", logged)
    await session.commit()
    return result


async def connections(session: AsyncSession, rep_id: uuid.UUID, body: ConnectionsBody, now: datetime) -> ConnectionsResult:
    """The Connections page is proof: the request was sent and accepted. The open connect step is confirmed and the prospect is marked connected, which
    makes their next message due, as an accepted event does. Only the counts are kept of the list."""
    rep = await heard(session, rep_id, now)
    read_at = when(body.read_at, now)
    matcher = Matcher(session, rep_id)
    await matcher.prime([row.linkedin_url for row in body.connections])
    result = ConnectionsResult(received=len(body.connections))
    logged: list[Row] = []
    seen_in_post: set[uuid.UUID] = set()
    for row in body.connections:
        found = await matcher.find(row.linkedin_url, row.person_name, row.headline, seen=reads.CONNECTED, seen_on=labels.day_of(row.connected_label, read_at) or read_at.date())
        label_day = labels.day_of(row.connected_label, read_at)
        logged.append(Row({"name": text(row.person_name), "address": text(row.linkedin_url), "headline": text(row.headline), "label": text(row.connected_label), "label_days": (read_at.date() - label_day).days if label_day else None, "sent_days_ago": None}, *verdict_of(found, matcher.reason, seen_in_post), found, "connected"))
        if found is None:
            result.dropped += 1
            continue
        result.matched += 1
        day = labels.day_of(row.connected_label, read_at)
        at = datetime.combine(day, time(12)) if day is not None and day <= read_at.date() else read_at
        await reads.note(session, rep_id, found, reads.CONNECTED, day if day is not None and day <= read_at.date() else None, "connections", now)
        if await confirm_step(session, rep_id, found, "connect", "connections", at, now):
            result.confirmed += 1
        contact = await session.get(ProspectRecord, found)
        if contact is not None:
            await events._accepted(session, contact, rep_id, at, now)
    rep.connections_last_at, rep.connections_received, rep.connections_matched, rep.connections_dropped = read_at, result.received, result.matched, result.dropped
    result.waiting_now = await waiting_now(session, rep_id)
    await intake_log.record(session, rep_id, client_of(rep), "connections", logged)
    await session.commit()
    return result


async def _connected_by_thread(session: AsyncSession, contact: ProspectRecord, rep_id: uuid.UUID, at: datetime, now: datetime) -> None:
    """A conversation means they are connected: as the Connections read does, once (only until the rep's link is connected), and never against a person's decision. No connect is counted."""
    link = await session.scalar(select(linkedin_touch._l.status).where(linkedin_touch._l.contact_id == contact.id, linkedin_touch._l.user_id == rep_id))
    if link in linkedin_rules.CONNECTED_OR_LATER or not await conversation_messages._may_act(session, contact):
        return
    await linkedin_touch.set_link(session, contact.id, rep_id, "connected", min(at, now))  # the link and the waiting message only: contact.linkedin_status is left to the Connections read and accepted events
    await events._next_message_due(session, contact, rep_id, now)


async def _by_name_queue(session: AsyncSession, rep_id: uuid.UUID, matcher: Matcher, conversation: MonitorConversation, row_key: str | None, now: datetime) -> tuple[uuid.UUID | None, bool]:
    """(person, True) when the row's name is exactly one person's among the rep's open steps, that step is a message step the fit-hold has not stopped, and the thread shows a message the rep sent since it was made."""
    people = await matcher.steps_by_name(conversation.person_name)
    seen_at = when(conversation.observed_at, now)
    if len(people) > 1:
        if row_key and len(people) <= MAX_SUGGESTED:
            for contact_id in people:
                await suggestions.suggest(session, rep_id, contact_id, row_key, "message", seen_at.date(), now, read_name=conversation.person_name, read_headline=getattr(conversation, "headline", None))
        return None, False
    if len(people) != 1:
        return None, False
    contact_id, (made, is_message) = next(iter(people.items()))
    draft = await _open_step(session, rep_id, contact_id, "message") if is_message else None
    if draft is None or await fit_hold.note_of(session, draft.enrollment_id):
        return None, False
    if not (any((t or "").strip() for t in conversation.new_sent) and seen_at >= made) and await sent_since_step(session, rep_id, contact_id, conversation, now) is None:
        return None, False
    if row_key:  # the one find() made for this exact name is not a question any more
        await session.execute(delete(suggestions._S).where(suggestions._S.rep_user_id == rep_id, suggestions._S.address_key == row_key[:500], suggestions._S.status == "pending"))
    return contact_id, True


async def monitor(session: AsyncSession, rep_id: uuid.UUID, body: MonitorBody, now: datetime) -> MonitorResult:
    rep = await heard(session, rep_id, now)
    rep.monitor_last_at = now
    rep.monitor_conversations = (rep.monitor_conversations or 0) + len(body.conversations)
    matcher = Matcher(session, rep_id)
    await matcher.prime([conversation.person_url for conversation in body.conversations], [conversation.person_url_kind for conversation in body.conversations])
    result = MonitorResult(received=len(body.conversations))
    logged: list[Row] = []
    seen_in_post: set[uuid.UUID] = set()
    for conversation in body.conversations:
        name_matched = False
        row_key = person_key(conversation.person_url)
        held_before = False  # a suggestion for this row that was answered No BEFORE this read: the rep's answer decides
        if reads.public_not_available(conversation.person_url, conversation.person_url_kind) and row_key:
            held_before = await suggestions.was_answered_no(session, rep_id, row_key)  # 13 Nov: only a No blocks; an open suggestion (an earlier read of the same address made one) does not
        found = await matcher.find(conversation.person_url, conversation.person_name, conversation.headline, conversation.person_url_kind, seen="message", seen_on=when(conversation.observed_at, now).date())
        if found is None and not held_before and reads.public_not_available(conversation.person_url, conversation.person_url_kind):
            # A member-id conversation (13 Nov, Rakesh): when its name is the full name of exactly one person with an open step for this rep, no company needed, it is them, but only for a
            # message step and only when the rep has sent a message since that step was made. Two or more people with the name: never settled, a suggestion for the rep. A group thread: never.
            found, name_matched = await _by_name_queue(session, rep_id, matcher, conversation, row_key, now)
            matcher.reason = "by_name_queue" if name_matched else matcher.reason
        # Metadata only: never a message's text, preview or label.
        directions = [(message.direction or "").lower() for message in conversation.messages]
        payload = {"name": text(conversation.person_name), "address": text(conversation.person_url), "headline": text(conversation.headline), "person_url_kind": text(conversation.person_url_kind), "observed_at": text(conversation.observed_at),
                   "messages": len(conversation.messages), "inbound": sum(1 for d in directions if d in ("in", "inbound", "received", "them")), "outbound": sum(1 for d in directions if d in ("out", "outbound", "sent", "me")),
                   "new_sent": bool(any((t or "").strip() for t in conversation.new_sent)), "new_received": len(conversation.new_received), "thread": thread_shape(conversation.thread_url),
                   "source": text(conversation.source), "day_label": text(conversation.day_label), "from_me": "(sent)" in conversation.new_sent}  # fmt: skip
        route = matcher.reason  # address, learned, name or by_name_queue: only the first two keep what they replied
        verdict, detail = verdict_of(found, matcher.reason, seen_in_post)
        row = Row(payload, verdict, detail, found, "conversation")
        logged.append(row)
        if found is None:
            if row_key and (conversation.new_received or conversation.messages):  # an open "Is this them?" question for this address holds what they wrote for the rep's answer (held_text.py); nothing else is kept
                if held := await held_text.hold(session, rep_id, row_key, conversation, now):
                    row.payload["held"] = held  # a count; never the text
            result.dropped += 1  # Not a prospect: nothing of it is written, kept or logged.
            rep.monitor_dropped = (rep.monitor_dropped or 0) + 1
            continue
        result.matched += 1
        rep.monitor_matched = (rep.monitor_matched or 0) + 1
        if (conversation.messages or conversation.new_sent) and not name_matched:  # a match by name alone confirms the message step only: it does not say they are connected
            await reads.note(session, rep_id, found, reads.CONNECTED, when(conversation.observed_at, now).date(), "monitor", now)  # a conversation means they are connected
        contact = await session.get(ProspectRecord, found)
        if contact is not None and not name_matched and conversation.thread_url and _THREAD.match(conversation.thread_url.strip()):
            contact.linkedin_thread_url, contact.linkedin_thread_rep_id = conversation.thread_url.strip(), rep_id
        if any((text or "").strip() for text in conversation.new_sent) and await confirm_step(session, rep_id, found, "message", "monitor", when(conversation.observed_at, now), now):
            result.cleared += 1
        elif (sent_on := await sent_since_step(session, rep_id, found, conversation, now)) is not None and await confirm_step(session, rep_id, found, "message", "monitor", sent_on, now):
            result.cleared += 1  # an older message in the thread, sent since the step was made: the step's own touch is logged first, so the backfilled one below adds none
        if contact is not None and not name_matched and (conversation.messages or conversation.new_sent):
            await _connected_by_thread(session, contact, rep_id, when(conversation.observed_at, now), now)
        # What the rep sent and what they replied, once each however often it is read; a reply is handled like any other (conversation.py).
        recorded = await conversation_messages.take(session, rep, found, conversation, when(conversation.observed_at, now), now, route=route)
        if recorded:
            row.payload["replies_recorded"] = recorded  # a count; never the text
    result.waiting_now = await waiting_now(session, rep_id)
    await intake_log.record(session, rep_id, client_of(rep), "monitor", logged)
    await session.commit()
    return result
