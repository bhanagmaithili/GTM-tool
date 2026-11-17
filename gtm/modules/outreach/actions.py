"""What a rep does to a draft on Review & send. Nothing here sends an email: approving only says it may go (spec 21.6)."""
from __future__ import annotations

import uuid
from datetime import datetime
from difflib import SequenceMatcher

from urllib.parse import quote, urlencode

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send import queue as linkedin_queue, settings as linkedin_settings
from gtm.modules.linkedin_send import verify
from gtm.modules.outreach import delivery, draft_check, drafter, fit_hold, hand_touch, inbox_limits, linkedin_touch, main_mailbox, making, own_mailbox, page, rep_learning, send_later, sender, system_tasks, tone_read, touches
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.schemas import BulkApprove, BulkResult, BulkSkipped, DraftCard, DraftDetail, DraftEdit, ManualSend, RegenerateDraft, ToneReadResult
from gtm.modules.outreach.vocabulary import CONNECT_NOTE_LIMIT, EMAIL_CHANNELS, HAND_CHANNELS, LINKEDIN_CHANNELS, MAX_LINKS, REPLY_EMAIL, WRITTEN_CHANNELS, link_count
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import actions as sequence_actions
from gtm.modules.sequences import engine, event_merge, rules, stops
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, StepRecord
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.outbound import BLOCKED_NOTE, is_test_lead, may_reach

_d = OutreachDraftRecord


async def _draft(session: AsyncSession, actor: Actor, draft_id: uuid.UUID) -> tuple[OutreachDraftRecord, EnrollmentRecord]:
    draft = await session.get(_d, draft_id)
    if draft is None:
        raise NotFound("That draft isn't there any more.")
    return draft, await sequence_actions.enrollment_for(session, actor, draft.enrollment_id)


def distance(before: str | None, after: str) -> int:
    """How many characters a rep changed."""
    opcodes = SequenceMatcher(None, before or "", after, autojunk=False).get_opcodes()
    return sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in opcodes if tag != "equal")


def _approvable(draft: OutreachDraftRecord, contact: ProspectRecord | None, past_optout: bool = False) -> str | None:
    """Why this can't be approved yet, or None. ``past_optout``: their account's AE or SDR started the campaign past a do not contact."""
    if draft.channel == "call_task":
        return "A call is done from the call screen."
    if draft.channel in HAND_CHANNELS:
        return "You send this one yourself. Mark it sent once it has gone."
    if draft.status != "draft":
        return "It isn't waiting for review."
    if draft.drafting_run_id:
        return "It's still being rewritten."
    words = (draft.body or "").strip()
    if draft.channel == "linkedin_connect":
        return f"A connection note has to be under {CONNECT_NOTE_LIMIT} characters." if len(words) >= CONNECT_NOTE_LIMIT else None
    if not words:
        return "There's nothing to send yet. Regenerate it, or write your own."
    if draft.channel in EMAIL_CHANNELS:
        if contact is None or not rules.can_be_emailed(contact, past_optout):
            return "Their email can't be sent to: it isn't graded A or B, it bounced, or it's at another company."
        if draft.thread == "new" and not (draft.subject or "").strip():
            return "A new thread needs a subject."
        if link_count(words) > MAX_LINKS:
            return "A campaign email can have one link at most."
    return None


def _subject_gap(draft: OutreachDraftRecord) -> str | None:
    """Asked last, after the message check, so no existing stop changes its words: that check stops a leftover {{...}} in the body, an unwritten
    AI piece included, but it doesn't read the subject."""
    return "The subject still has a placeholder in double braces. Fill that in first." if "{{" in (draft.subject or "") else None


async def _reads_right(session: AsyncSession, draft: OutreachDraftRecord, now: datetime) -> str | None:
    """Why the words can't go, or None. A stored draft takes its fixes here, so what's approved is what the card showed. A rep's own words are never changed for them."""
    checked = await draft_check.for_draft(session, draft, now)
    if checked is None:
        return None
    stops = checked.stops if draft.edited else checked.stops_after_fix
    if stops:
        return stops[0]
    if not draft.edited:
        draft.body = draft.generated_body = checked.text
    return None


async def _approve(session: AsyncSession, actor: Actor, draft: OutreachDraftRecord, now: datetime, *, marked_by_rep: bool = False) -> None:
    draft.status, draft.approved_by, draft.approved_at = "approved", actor.user_id, now
    delivery.clear(draft, now)
    draft.opened_at = draft.opened_at or now
    await rep_learning.capture(session, draft, draft_check.kind_of(draft.channel), now)
    if draft.signal_id:
        await system_tasks.close(session, now=now, status="completed", system_key=f"signal_touch:{draft.id}")
    # Approving is theirs to do, but it never sends to a Not a fit account or a rejected person: the card says so in Needs you.
    if await fit_hold.hold_if_due(session, draft, now):
        return
    await linkedin_queue.on_approved(session, draft, actor.user_id, now, marked_by_rep=marked_by_rep)


async def _not_with_watchtower(session: AsyncSession, draft_id: uuid.UUID, now: datetime) -> None:
    """Watchtower may be sending it this minute, so a rep can't take it back or send it twice."""
    if await linkedin_queue.taken_now(session, draft_id, now):
        raise Unprocessable("Watchtower has this one right now, so it's too late to change.")
    await linkedin_queue.cancel_for_draft(session, draft_id, now)


async def _card(session: AsyncSession, draft: OutreachDraftRecord) -> DraftCard:
    await session.flush()
    return await page.card_of(session, draft.id)


async def open_draft(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DraftDetail:
    draft, _ = await _draft(session, actor, draft_id)
    draft.opened_at = draft.opened_at or now
    await session.commit()
    return await page.detail_of(session, draft.id, now)


async def read_tone(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> ToneReadResult:
    """Once per draft's words: its first opening, and again if they change. What's found stays on the draft, so it isn't paid for twice."""
    draft, enrollment = await _draft(session, actor, draft_id)
    checked = await draft_check.for_draft(session, draft, now, enrollment=enrollment) if draft.status == "draft" else None
    if checked is None:
        return ToneReadResult(ran=True)
    shown = draft.body if draft.edited else checked.text
    kept = draft_check.kept_tone(draft, shown)
    if kept is not None:
        return ToneReadResult(ran=True, flags=list(kept))
    found = await tone_read.read(session, user_id=actor.user_id, words=shown, kind=draft_check.kind_of(draft.channel), known=checked.flags, wait=tone_read.WAIT_ON_CARD)
    if found.ran:
        draft_check.keep_tone(draft, shown, found.flags)
    await session.commit()
    return ToneReadResult(ran=found.ran, flags=list(found.flags), note=found.note)


async def edit(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, body: DraftEdit, now: datetime) -> DraftCard:
    draft, _ = await _draft(session, actor, draft_id)
    if draft.status == "draft" and draft.channel in HAND_CHANNELS:  # the rep's own message, changed before they copy it: nothing to check or learn from
        draft.body, draft.edited, draft.updated_at, draft.error = body.body, body.body != draft.generated_body, now, None
        await session.commit()
        return await page.card_of(session, draft.id)
    if draft.status != "draft" or draft.channel not in WRITTEN_CHANNELS:
        raise Unprocessable("Only a draft waiting for review can change.")
    draft.subject = None if draft.thread == "reply" else (body.subject or "").strip() or None
    draft.body = body.body
    # Saving what the card showed, which was the draft tidied, isn't a rep changing it.
    tidied = await draft_check.for_draft(session, draft, now, words=draft.generated_body) if draft.generated_body else None
    draft.edited = draft.generated_body is None or (body.body != draft.generated_body and (tidied is None or body.body.strip() != tidied.text.strip()))
    draft.edit_distance = distance(draft.generated_body, body.body) if draft.edited else None
    draft.updated_at, draft.error = now, None
    card = await _card(session, draft)
    await session.commit()
    return card


async def approve(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime, send_after: datetime | None = None) -> DraftCard:
    draft, _ = await _draft(session, actor, draft_id)
    later = send_later.when(send_after, now)
    if later is not None and draft.channel not in EMAIL_CHANNELS:
        raise Unprocessable("Send later is for emails. You send a LinkedIn step yourself on LinkedIn, then press Mark sent.")
    await linkedin_settings.stop_if_out_of_date(session, actor.user_id)
    # Not a fit or rejected (fit_hold): nothing goes to them, so it isn't approved at all. Pause or end the campaign instead.
    past = draft.enrollment_id in await stops.past_optout(session, [draft.enrollment_id])
    if reason := await fit_hold.note_of(session, draft.enrollment_id) or _approvable(draft, await session.get(ProspectRecord, draft.contact_id), past) or await _reads_right(session, draft, now) or _subject_gap(draft):
        raise Unprocessable(reason)
    await _approve(session, actor, draft, now)
    draft.send_after = later
    card = await _card(session, draft)
    await session.commit()
    return card


async def bulk_approve(session: AsyncSession, actor: Actor, body: BulkApprove, now: datetime) -> BulkResult:
    """One step type at a time, and only what someone has actually opened."""
    await linkedin_settings.stop_if_out_of_date(session, actor.user_id)
    drafts = [(await _draft(session, actor, draft_id))[0] for draft_id in dict.fromkeys(body.ids)]
    if len({draft.channel for draft in drafts}) > 1:
        raise Unprocessable("Approve one step type at a time.")
    approved = 0
    skipped = []
    for draft in drafts:
        past = draft.enrollment_id in await stops.past_optout(session, [draft.enrollment_id])
        reason = "Open it first." if draft.opened_at is None else await fit_hold.note_of(session, draft.enrollment_id) or _approvable(draft, await session.get(ProspectRecord, draft.contact_id), past) or await _reads_right(session, draft, now) or _subject_gap(draft)
        if reason:
            skipped.append(BulkSkipped(id=draft.id, reason=reason))
            continue
        await _approve(session, actor, draft, now)
        approved += 1
    await session.commit()
    return BulkResult(approved=approved, skipped=skipped)


async def unapprove(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DraftCard:
    """Changed their mind before it went. Waits for a worker that's taking it right now, then says so if it was too late."""
    await _draft(session, actor, draft_id)
    draft = await session.get(_d, draft_id, with_for_update=True, populate_existing=True)
    if draft.status not in ("approved", "scheduled"):
        raise Unprocessable("It isn't waiting to go.")
    if draft.claimed_at is not None:
        raise Unprocessable("It's going now, so it's too late to cancel.")
    await _not_with_watchtower(session, draft_id, now)
    draft.status, draft.approved_by, draft.approved_at, draft.scheduled_for = "draft", None, None, None
    draft.capacity_wait, draft.send_note, draft.manual_opened_at, draft.send_after = False, None, None, None
    delivery.clear(draft, now)
    if draft.sent_at is None:
        draft.outreach_inbox_id = None
    card = await _card(session, draft)
    await session.commit()
    return card


async def regenerate(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, body: RegenerateDraft, now: datetime) -> DraftCard:
    draft, enrollment = await _draft(session, actor, draft_id)
    if draft.status != "draft" or draft.channel not in WRITTEN_CHANNELS:
        raise Unprocessable("Only a draft waiting for review can be rewritten.")
    await drafter.queue_one(session, draft, enrollment.sender_id, (body.instruction or "").strip() or None, actor.user_id, now)
    card = await _card(session, draft)
    await session.commit()
    return card


async def skip(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> None:
    """On to the next step. A signal touch sits outside the schedule, so skipping one just drops it."""
    draft, _ = await _draft(session, actor, draft_id)
    if draft.run_id is None:
        await discard(session, actor, draft_id, now)
        return
    run = await session.get(RunRecord, draft.run_id)
    if run is None or run.status not in ("scheduled", "waiting", "attention", "queued"):
        raise Unprocessable("This step is already over.")
    await _not_with_watchtower(session, draft.id, now)
    delivery.clear(draft, now)
    await engine.skip(session, run)
    await session.commit()


async def discard(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> None:
    """Throw these words away. The step stays, and gets written again when it's next looked at."""
    draft, enrollment = await _draft(session, actor, draft_id)
    if draft.status not in ("draft", "approved", "held"):
        raise Unprocessable("It can't be thrown away now.")
    await _not_with_watchtower(session, draft.id, now)
    draft.status, draft.drafting_run_id, draft.updated_at = "discarded", None, now
    await session.flush()
    if draft.run_id is None:
        await system_tasks.close(session, now=now, status="dismissed", system_key=f"signal_touch:{draft.id}")
        await session.commit()
        return
    run = await session.get(RunRecord, draft.run_id)
    step = await session.get(StepRecord, run.step_id) if run is not None and run.step_id else None
    if run is not None and step is not None:
        contact = await session.get(ProspectRecord, draft.contact_id)
        account = await session.get(AccountRecord, contact.company_id) if contact and contact.company_id else None
        sender, conf = await engine.person(session, enrollment), await engine.settings(session)
        session.add(making.blank_draft(enrollment, run, step, draft.contact_id, draft.account_company_id, thread=draft.thread, values=await event_merge.fill(session, enrollment, engine.merge_values(contact, account, sender[2])), conf=conf, now=now))
    await session.commit()


async def mark_sent(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime, note: str | None = None) -> None:
    """A step the rep sent by hand: LinkedIn, or an email set to go from their main mailbox. It's logged like any touch, and the campaign moves on.

    With LinkedIn checking on (linkedin_send/verify.py), a LinkedIn step instead waits for Watchtower to find it first."""
    draft, _ = await _draft(session, actor, draft_id)
    if draft.channel in LINKEDIN_CHANNELS and (held := await fit_hold.note_of(session, draft.enrollment_id)):
        raise Unprocessable(held)  # Not a fit or rejected: nothing goes to them, so it can't be marked sent either.
    if draft.channel in HAND_CHANNELS:
        await hand_touch.mark_sent(session, draft, actor.user_id, now)
        await session.commit()
        return
    personal_email = draft.channel == "email" and draft.send_via == sender.PERSONAL
    if draft.channel not in LINKEDIN_CHANNELS and not personal_email:
        raise Unprocessable("Only a step sent by hand is marked sent.")
    if draft.channel in LINKEDIN_CHANNELS and await verify.is_on(session):
        await _not_with_watchtower(session, draft.id, now)
        await verify.request(session, draft, actor.user_id, note, now)
        await session.commit()
        return
    if draft.status != "approved":
        raise Unprocessable("Approve it first.")
    if not personal_email:
        await _not_with_watchtower(session, draft.id, now)
        await linkedin_touch.record_sent(session, draft, actor.user_id, now)
        delivery.mark(draft, delivery.DONE_BY_HAND, None, None, now)
        await session.commit()
        return
    draft.status, draft.sent_at = "sent", now
    delivery.mark(draft, delivery.DONE_BY_HAND, None, None, now)
    contact = await session.get(ProspectRecord, draft.contact_id)
    activity_id = await touches.log_email(session, contact_id=draft.contact_id, by=actor.user_id, source="campaign", content=draft.body, subject=draft.subject, sender=actor.email, to=contact.email if contact else None, message_id=None, metadata={"event": "email_sent_manually", "step_index": draft.step_index, "draft_id": str(draft.id)}, now=now)
    if draft.signal_id:
        await system_tasks.close(session, now=now, status="completed", system_key=f"signal_touch:{draft.id}")
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    if run is not None:
        run.activity_id = activity_id
        await engine.advance(session, run, status="done", outcome="sent", at=now)
    await session.commit()


async def linkedin_opened(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DraftCard:
    """The rep opened LinkedIn from the step (Open link): it says Waiting for Watchtower to confirm at once, until Watchtower's report confirms it (Rakesh, 5 Nov:
    no waiting). The first click time is kept, so this is safe to repeat. The step's status doesn't change."""
    draft, _ = await _draft(session, actor, draft_id)
    if draft.channel not in LINKEDIN_CHANNELS:
        raise Unprocessable("Only a LinkedIn step is opened on LinkedIn.")
    if draft.status in ("sent", "skipped", "discarded"):
        raise Unprocessable("It's already gone, or been skipped.")
    if draft.linkedin_clicked_at is None:
        draft.linkedin_clicked_at = now
    await session.commit()
    return await _card(session, draft)


async def mark_connect_sent(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> None:
    """Interim Mark sent, for a connection request the rep says they already sent (3 Nov 2026). It's approved as it stands and
    goes to their Watchtower to check: an invitation or connection already there makes the step done. Watchtower sends nothing; if it finds none, the rep sends it."""
    draft, enrollment = await _draft(session, actor, draft_id)
    if draft.channel != "linkedin_connect":
        raise Unprocessable("Only a connection request can be marked sent here.")
    if await verify.is_on(session):  # Rakesh: the checked Mark sent only checks, never sends; it replaces this one.
        await mark_sent(session, actor, draft_id, now)
        return
    if draft.status not in ("draft", "held"):
        raise Unprocessable("It's already gone, or been approved.")
    if not await linkedin_settings.sending_on(session, enrollment.sender_id if enrollment is not None else None):
        raise Unprocessable("Watchtower isn't sending for you, so it can't check LinkedIn. Approve it and send it yourself, then Mark sent.")
    contact = await session.get(ProspectRecord, draft.contact_id)
    if contact is None or not (contact.linkedin_url or "").strip():
        raise Unprocessable("They have no LinkedIn profile on file, so Watchtower can't check it.")
    # A held card is approved as it stands, as Mark sent is the rep's say-so; a draft goes through the usual checks first.
    if why := (_approvable(draft, contact) if draft.status == "draft" else "It's still being rewritten." if draft.drafting_run_id else None):
        raise Unprocessable(why)
    await _approve(session, actor, draft, now, marked_by_rep=True)
    await session.commit()


def _compose_url(account: str, to: str | None, subject: str | None, body: str, send_as: str | None = None) -> str:
    """An alias is written from the Gmail of the mailbox it sends through, with the alias already chosen in From (spec 49.6)."""
    query = urlencode({"view": "cm", "fs": "1", "to": to or "", "su": subject or "", "body": body, **({"from": send_as} if send_as else {})})
    return f"https://mail.google.com/mail/u/{quote(account)}/?{query}"


async def send_manually(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> ManualSend:
    """Gmail's compose window, filled in (spec 22.3). Reading what left the inbox is what marks it sent and links it back here."""
    draft, enrollment = await _draft(session, actor, draft_id)
    await linkedin_settings.stop_if_out_of_date(session, actor.user_id)
    contact = await session.get(ProspectRecord, draft.contact_id)
    if draft.channel not in EMAIL_CHANNELS or draft.status != "approved":
        raise Unprocessable("Only an approved email can be sent by hand.")
    if contact is None or not may_reach(contact.email) or is_test_lead(contact):
        raise Unprocessable(BLOCKED_NOTE)
    subject = draft.subject
    if draft.channel == REPLY_EMAIL:
        subject = sender.subject_of_answer(draft)
    elif draft.thread == "reply":
        last = await sender.last_sent(session, enrollment.id)
        original = (last.subject or "").strip() if last is not None else ""
        subject = original if original.lower().startswith("re:") else f"Re: {original}" if original else None
    words = "\n\n".join(part for part in ((draft.body or "").strip(), draft.ps_line) if part)
    # Someone on a live deal never hears from an outreach inbox, even by hand.
    if draft.send_via == sender.PERSONAL or await own_mailbox.on_live_deals(session, [draft.contact_id]):
        draft.manual_opened_at, draft.updated_at = now, now
        await session.commit()
        return ManualSend(url=_compose_url("0", contact.email, subject, words), inbox_email=None)
    if not draft.capacity_wait:
        raise Unprocessable("It can go by hand once its inboxes are full for the day.")
    conf = await engine.settings(session)
    outreach, today = outreach_settings(conf), await inbox_limits.days_for(session, conf, now, [enrollment.sender_id])
    sticky = await sender.sticky_inbox(session, draft.contact_id, enrollment.sender_id) or draft.chosen_inbox_id
    inboxes = (await session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.id == sticky if sticky else OutreachInboxRecord.user_id == enrollment.sender_id))).all()
    # A warming inbox can't be sent from by the CRM, but a rep can use it by hand: they've seen the warning on the card.
    able = [inbox for inbox in inboxes if inbox.status == inbox_limits.INBOX_ACTIVE]
    if not able:
        raise Unprocessable("None of the inboxes it could go from can send right now.")
    inbox = max(able, key=lambda item: inbox_limits.room(item, outreach, now, today))
    draft.manual_opened_at, draft.outreach_inbox_id, draft.updated_at = now, inbox.id, now
    await session.commit()
    if inbox_limits.is_alias(inbox):
        through = await inbox_limits.parent_inbox(session, inbox)
        parent = through or await main_mailbox.of(session, inbox.user_id, inbox.send_via_mailbox_id)
        main = (parent.email if parent else None) or (await own_mailbox.main_addresses(session, [inbox.user_id])).get(inbox.user_id) or "0"
        return ManualSend(url=_compose_url(main, contact.email, subject, words, send_as=inbox.send_as_address or inbox.email), inbox_email=inbox.email)
    return ManualSend(url=_compose_url(inbox.email, contact.email, subject, words), inbox_email=inbox.email)


async def retry(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DraftCard:
    """Send it again after a failure. A rep's own word that it hasn't gone, so this is never automatic."""
    draft, _ = await _draft(session, actor, draft_id)
    if draft.status != "failed" or draft.bounced_at is not None:
        raise Unprocessable("Only a send that failed can be tried again.")
    draft.status, draft.error, draft.send_attempts = "approved", None, 0
    delivery.clear(draft, now)
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    if run is not None and run.status == "attention":
        run.status, run.attention, run.updated_at = "waiting", None, now
    card = await _card(session, draft)
    await session.commit()
    return card
