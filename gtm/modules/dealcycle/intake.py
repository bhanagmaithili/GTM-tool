"""Taking in what a run returned (spec 33.11, 33.16). Everything it writes is a draft, or something a rep can accept. Nothing goes anywhere from here."""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import commitments, contract, copies, files as deal_files, guards, reading, replies, store, tell
from gtm.modules.outreach import own_mailbox, writing_store
from gtm.modules.dealcycle.models import DealDocumentRecord, DealDraftRecord, DealStateRecord, MeetingStateRecord
from gtm.modules.dealcycle.payload import _activities as a
from gtm.modules.dealcycle.senders import sender_for  # noqa: F401  (sender_for is imported from here too)
from gtm.modules.dealcycle.vocabulary import (
    UNLISTED_PROMPTS,
    BELL_BRIEF, BELL_NUDGE, BELL_PRICING, BOOKED, BRIEF_REFRESH, DOC, DOC_PENDING, DRAFT, EMAIL, INVITE, MOMENTUM, NEEDS_PRICING, OPEN_DRAFTS, ROI, ROI_KEY, SINGLE_SLOTS, WATCH,
)  # fmt: skip
from gtm.modules.deals.models import DealRecord
from gtm.modules.mailboxes import privacy
from gtm.modules.meetings.repo import meetings
from gtm.modules.meetings.work import hidden_ids
from gtm.modules.prompts.deal_catalog import DEAL_PROMPTS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sales_library import service as library
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.identity import UserRecord

logger = logging.getLogger(__name__)

_d = DealDraftRecord
_doc = DealDocumentRecord
MAX_ALERTS = 20
NEXT_MEETING_KEY = "deal.next_meeting_prep"


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _emails(value: Any) -> list[str]:
    found = value if isinstance(value, list) else [value] if isinstance(value, str) else []
    addresses = [item.get("email") if isinstance(item, dict) else item for item in found]
    return list(dict.fromkeys(item.strip().lower() for item in addresses if isinstance(item, str) and "@" in item))


INTRO_KEY = "deal.intro_email"
_REPLY_PREFIX = re.compile(r"^(?:\s*re:\s*)+", re.IGNORECASE)


def _list_of_text(value: Any) -> list[str]:
    return [item.strip() for item in value if isinstance(item, str) and item.strip()] if isinstance(value, list) else []


def why_of(key: str) -> str | None:
    prompt = DEAL_PROMPTS.get(key)
    return f"{prompt.step}: {prompt.purpose}" if prompt else UNLISTED_PROMPTS[key][1] if key in UNLISTED_PROMPTS else None


async def _thread_of(session: AsyncSession, deal_id: uuid.UUID, sender_id: uuid.UUID | None) -> tuple[str | None, str | None]:
    """The sender's own Gmail thread and the message to answer. Gmail's thread IDs differ per mailbox, so another rep's won't do."""
    if sender_id is None:
        return None, None
    email = await session.scalar(select(UserRecord.email).where(UserRecord.id == sender_id))
    row = (await session.execute(
        select(a.c.metadata).where(a.c.deal_id == deal_id, a.c.type == "email", a.c.metadata["synced_by_email"].astext == (email or "")).order_by(a.c.created_at.desc()).limit(1)
    )).first()  # fmt: skip
    meta = row.metadata if row is not None and isinstance(row.metadata, dict) else {}
    last = await session.execute(select(a.c.metadata, a.c.email_message_id).where(a.c.deal_id == deal_id, a.c.type == "email").order_by(a.c.created_at.desc()).limit(1))
    latest = last.first()
    latest_meta = latest.metadata if latest is not None and isinstance(latest.metadata, dict) else {}
    return meta.get("gmail_thread_id"), latest_meta.get("rfc_message_id") or latest_meta.get("message_id") or (latest.email_message_id if latest is not None else None)


async def _subject_of_thread(session: AsyncSession, deal: DealRecord) -> str | None:
    """An answer the agent gave no subject: the thread's own, as Gmail needs it to stay in the thread. Only from mail clearly mapped to the account
    (gtm.modules.mailboxes.privacy)."""
    seen_by = await privacy.for_record(session, deal.assigned_to_id, deal.sdr_id)
    last = await session.scalar(select(a.c.email_subject).where(a.c.deal_id == deal.id, a.c.type == "email", a.c.email_subject.is_not(None), a.c.email_subject != "",
                                                              privacy.emails_seen(a, seen_by)).order_by(a.c.created_at.desc()).limit(1))  # fmt: skip
    return f"Re: {_REPLY_PREFIX.sub('', last)}" if last else None


async def _blocked_recipients(session: AsyncSession, emails: list[str]) -> set[str]:
    if not emails:
        return set()
    rows = (await session.execute(select(ProspectRecord.email).where(ProspectRecord.do_not_contact.is_(True), ProspectRecord.email.in_(emails)))).all()
    return {str(row[0]).lower() for row in rows if row[0]}


async def tell_approver(session: AsyncSession, deal: DealRecord, approvers: list[str], message: str, now: datetime, dedupe: str) -> None:
    """The first on the list who has an account. Nobody further down is asked until it reaches them."""
    for email in approvers:
        person = await session.scalar(select(UserRecord).where(UserRecord.email == email).limit(1))
        if person is not None:
            await tell.nudge(session, person.id, BELL_PRICING, f"Pricing to approve: {deal.name}", message, deal, now, dedupe=f"{dedupe}:{person.id}")
            return


async def _pricing_needed(session: AsyncSession, deal: DealRecord, title: str, now: datetime, dedupe: str) -> None:
    settings = await store.settings_of(session)
    await tell_approver(session, deal, store.approvers_in_order(settings), f"{title} mentions pricing or commercial terms, and can't go until it's been approved.", now, dedupe)


async def save_draft(session: AsyncSession, run: StudioRunRecord | None, deal: DealRecord, item: dict[str, Any], now: datetime, *, meeting_id: uuid.UUID | None = None, commitment_id: uuid.UUID | None = None, into: DealDraftRecord | None = None) -> DealDraftRecord | None:
    key = _text(item.get("prompt_key"))
    if key is None:
        return None
    request = (run.request or {}) if run is not None else {}
    version = item.get("prompt_version") if isinstance(item.get("prompt_version"), int) else (request.get("prompt_versions") or {}).get(key)
    channel = INVITE if item.get("channel") == INVITE else EMAIL
    made_here = frozenset(url for url in (await session.scalars(select(_doc.url).where(_doc.deal_id == deal.id, _doc.url.is_not(None)))).all())
    attachments, flags = await guards.clean_attachments(session, item.get("attachments"), made_here=made_here)
    items, proof = await library.known_links(session)
    subject, body = _text(item.get("subject")), _text(item.get("body"))
    if subject is None and channel == EMAIL:
        subject = await _subject_of_thread(session, deal)
    if body and channel == EMAIL:
        to_people = _emails(item.get("to"))
        names = await reading.first_names(session, set(to_people[:1]))
        signing = sender_for(deal, key)
        signed = signing in await own_mailbox.main_signatures(session, [signing])
        body = reading.check_body(body, reading.greeted(to_people, names), await reading.sender_name(session, signing), key, signed=signed).text
        await writing_store.record(session, None, "deal_email", body, now)
    # Mail clients stack them, and an agent echoes what it was sent. One is enough, and Gmail keeps the thread either way.
    subject = f"Re: {_REPLY_PREFIX.sub('', subject)}" if subject and _REPLY_PREFIX.match(subject) else subject
    flags += guards.stray_links(body, attachments, {*items, *proof, *made_here})
    flags += guards.unclaimed_flags(subject, body)
    sender = sender_for(deal, key)
    to = _emails(item.get("to"))
    blocked = await _blocked_recipients(session, to)
    if blocked:
        to = [email for email in to if email not in blocked]
        flags.append(f"Left off, as they've asked not to be contacted: {', '.join(sorted(blocked))}")
    cc = await copies.for_deal(session, deal, key, sender, _emails(item.get("cc")))
    pricing = bool(item.get("contains_pricing")) or guards.mentions_pricing(subject, body, *[attachment["name"] for attachment in attachments])
    meeting = meeting_id or (uuid.UUID(str(request["meeting_id"])) if request.get("meeting_id") else None)
    row = into
    if row is None:
        row = await session.scalar(select(_d).where(_d.deal_id == deal.id, _d.prompt_key == key, _d.channel == channel, _d.status.in_(OPEN_DRAFTS), _d.meeting_id == meeting if meeting else _d.meeting_id.is_(None)).limit(1))
        if row is not None and row.edited:
            # What a rep has changed stays theirs. A later run doesn't overwrite it.
            return row
    if row is None and await session.scalar(select(_d.id).where(_d.deal_id == deal.id, _d.prompt_key == key, _d.channel == channel, _d.ignored_at.is_not(None), _d.meeting_id == meeting if meeting else _d.meeting_id.is_(None)).limit(1)):
        return None  # The rep ignored this one, with a reason, and that stays: a later run doesn't bring it back (10 Nov 2026).
    if row is None:
        thread_id, in_reply_to = await _thread_of(session, deal.id, sender)
        row = _d(id=uuid.uuid4(), deal_id=deal.id, meeting_id=meeting, commitment_id=commitment_id, prompt_key=key, thread_id=_text(item.get("thread_id")) or thread_id, in_reply_to=in_reply_to, created_at=now)
        session.add(row)
    row.run_id, row.prompt_version, row.channel, row.why, row.sender_id = run.id if run is not None else None, version, channel, _text(item.get("why")) or why_of(key), sender
    row.to_emails, row.cc_emails, row.subject, row.body, row.generated_body = to, cc, subject, body, body
    # What the rep took off stays off, and the files they added stay on, whatever the agent proposes this time.
    taken_off = set(row.removed_attachments or [])
    held = [one for one in row.attachments or [] if deal_files.is_file(one)]
    on_already = {name for h in held for name in deal_files.keys(h)}
    attachments = [one for one in attachments if not deal_files.keys(one) & (taken_off | on_already)] + held
    row.attachments, row.ae_checklist, row.flags = attachments, _list_of_text(item.get("ae_checklist")), flags
    row.invite = item.get("invite") if isinstance(item.get("invite"), dict) else row.invite
    row.pricing_required, row.status, row.edited, row.error, row.drafting_run_id, row.updated_at = pricing, NEEDS_PRICING if pricing else DRAFT, False, None, None, now
    row.pricing_first_by_id, row.pricing_first_at, row.pricing_approved_by_id, row.pricing_approved_at = None, None, None, None
    if not to and channel == EMAIL:
        row.flags = [*row.flags, "It has nobody to go to yet. Add someone before approving."]
    if not subject and channel == EMAIL:
        row.flags = [*row.flags, "It has no subject yet. Add one before approving."]
    await session.flush()
    if pricing:
        await _pricing_needed(session, deal, f'"{subject or key}"', now, f"pricing:{row.id}")
    if key == INTRO_KEY:
        await tell.clear_bells(session, f"intro_missing:{deal.id}", now)
    return row


async def _save_documents(session: AsyncSession, run: StudioRunRecord | None, deal: DealRecord, raw: Any, now: datetime, *, into: DealDocumentRecord | None = None) -> int:
    """A list, or {documents: [...], roi_model: {...}} from the two docs steps (spec 33.16)."""
    request = (run.request or {}) if run is not None else {}
    versions = request.get("prompt_versions") or {}
    items, roi = contract.documents_of(raw)
    made = 0
    for item in items:
        key = _text(item.get("prompt_key")) or "deal.custom_onepager"
        content = _text(item.get("content_markdown"))
        if content is None:
            continue
        if into is None and await session.scalar(select(_doc.id).where(_doc.deal_id == deal.id, _doc.prompt_key == key, _doc.ignored_at.is_not(None)).limit(1)):
            continue  # The rep ignored this document, with a reason, and that stays.
        pricing = bool(item.get("contains_pricing")) or guards.mentions_pricing(item.get("title"), content)
        row = into or _doc(id=uuid.uuid4(), deal_id=deal.id, created_at=now)
        row.run_id, row.prompt_key, row.prompt_version, row.kind, row.title, row.why = run.id if run is not None else None, key, versions.get(key), DOC, _text(item.get("title")) or (DEAL_PROMPTS[key].title if key in DEAL_PROMPTS else "Document"), _text(item.get("why")) or why_of(key)
        row.content_markdown, row.owner_id, row.ae_checklist, row.pricing_required, row.status, row.updated_at, row.error, row.drafting_run_id = content, deal.assigned_to_id or deal.sdr_id, _list_of_text(item.get("ae_checklist")), pricing, DOC_PENDING, now, None, None
        row.pricing_first_by_id, row.pricing_first_at, row.pricing_approved_by_id, row.pricing_approved_at, row.flags = None, None, None, None, [*(item.get("flags") or []), *guards.unclaimed_flags(item.get("title"), content)]
        session.add(row)
        made += 1
        into = None
    if roi is not None and isinstance(roi.get("inputs"), list):
        checklist = _list_of_text(roi.get("gaps"))
        session.add(_doc(
            id=uuid.uuid4(), deal_id=deal.id, run_id=run.id if run is not None else None, prompt_key=ROI_KEY, prompt_version=versions.get(ROI_KEY), kind=ROI, title=f"{deal.name} ROI model (draft)", why=why_of(ROI_KEY), roi=roi,
            owner_id=deal.assigned_to_id or deal.sdr_id, ae_checklist=checklist, status=DOC_PENDING, created_at=now, updated_at=now,
        ))  # fmt: skip
        made += 1
    return made


def _momentum(state: DealStateRecord, value: Any, now: datetime, reason: str | None = None) -> None:
    status = value.get("status") if isinstance(value, dict) else value
    if status in MOMENTUM:
        state.momentum, state.momentum_at = status, now
        state.momentum_reason = (_text(value.get("reason")) if isinstance(value, dict) else None) or reason


def _alert_words(item: dict[str, Any]) -> str:
    return next((str(item[key]).strip().lower() for key in ("text", "title", "message", "summary") if item.get(key)), "")


def _alerts_after(older: list[dict[str, Any]] | None, raised: list[dict[str, Any] | str], now: datetime) -> list[dict[str, Any]]:
    """This run's flags first, stamped so the deal can show what's current and fold the rest away. One that's raised again isn't kept twice."""
    fresh = [{**({"text": item} if isinstance(item, str) else item), "at": now.isoformat()} for item in raised]
    said = {_alert_words(item) for item in fresh}
    return [*fresh, *(item for item in older or [] if _alert_words(item) not in said)][:MAX_ALERTS]


def _updates(state: DealStateRecord, raw: list[dict[str, Any]]) -> None:
    """What the AE can accept with a click. Anything already decided stays decided."""
    decided = [item for item in state.suggested_updates or [] if item.get("status") != "open"]
    fresh = [{"id": str(uuid.uuid4()), "field": str(item["field"]), "value": item.get("value"), "reason": _text(item.get("reason")), "status": "open"} for item in raw]
    state.suggested_updates = [*decided[-20:], *fresh]


async def _meeting_of(session: AsyncSession, request: dict[str, Any]) -> MeetingStateRecord | None:
    return await session.get(MeetingStateRecord, uuid.UUID(str(request["meeting_id"]))) if request.get("meeting_id") else None


async def _agreed_next(session: AsyncSession, deal: DealRecord, state: DealStateRecord, reading: contract.Reading, request: dict[str, Any], now: datetime) -> None:
    """A next meeting was agreed, and the calendar has none: a draft invite, at a time everyone at Beacon is free (spec 33.3)."""
    following, invite = reading.next_meeting, reading.invite
    if not (following.get("agreed") if "agreed" in following else invite):
        return
    booked = await session.scalar(select(meetings.c.id).where(meetings.c.deal_id == deal.id, meetings.c.scheduled_at > now, meetings.c.status != "cancelled", meetings.c.id.not_in(hidden_ids())).limit(1))
    drafted = await session.scalar(select(_d.id).where(_d.deal_id == deal.id, _d.prompt_key == NEXT_MEETING_KEY, _d.channel == INVITE, _d.status.in_(OPEN_DRAFTS)).limit(1))
    if booked or drafted:
        return
    item = {"kind": "next_invite", "title": _text(invite.get("title")) or deal.name, "minutes": invite.get("minutes") or invite.get("duration_minutes") or 30, "attendees": _emails(invite.get("attendees") or following.get("who")), "after": following.get("when") or invite.get("start") or invite.get("when"), "from_meeting": request.get("meeting_id")}
    state.pending_calendar = [*(state.pending_calendar or []), item]


async def apply(session: AsyncSession, run: StudioRunRecord, deal: DealRecord, output: dict[str, Any], now: datetime) -> dict[str, int]:
    request = run.request or {}
    state = await store.state_of(session, deal.id)
    reading = contract.read(output)
    if reading.unread:
        logger.warning("A deal cycle run sent fields the CRM doesn't read: %s", ", ".join(reading.unread))
    if reading.assessment is not None:
        state.assessment, state.assessed_at = reading.assessment, now
    if reading.has_updates:
        _updates(state, reading.updates)
    note = reading.deal_note
    if isinstance(note, dict) or _text(note):
        state.deal_note, state.note_at = note if isinstance(note, dict) else {"stands": _text(note)}, now
    _momentum(state, reading.momentum, now, reading.momentum_reason)
    if isinstance(reading.prep, dict):
        state.prep, state.prep_at = reading.prep, now
    elif _text(reading.prep):
        state.prep, state.prep_at = {"text": _text(reading.prep)}, now
    if reading.loss_review:
        state.loss_review, state.loss_review_detail = reading.loss_review, reading.loss_detail
    if request.get("event") == WATCH and request.get("watch_key"):
        state.watched_key = request["watch_key"]
    alerts = [item for item in reading.alerts if isinstance(item, (dict, str))]
    if alerts:
        state.alerts = _alerts_after(state.alerts, alerts, now)
    made_commitments = await commitments.take_in(session, deal, reading.commitments, request, now)
    meeting_state = await _meeting_of(session, request)
    drafted = 0
    for item in [*reading.drafts, *contract.reply_drafts(reading.reply or {})]:
        if await save_draft(session, run, deal, item, now) is not None:
            drafted += 1
    documents = await _save_documents(session, run, deal, reading.documents, now)
    if reading.intro_missing and not drafted:
        # The invite brings another run, which writes the intro. Until then whoever sends it should know why there isn't one.
        await tell.bell(session, sender_for(deal, INTRO_KEY), BELL_NUDGE, f"No intro yet: {deal.name}", f"The agent couldn't write the intro. It still needs: {reading.intro_missing}." + ("" if request.get("meeting_id") else " It'll write one when the invite is on the deal."), deal.id, now, dedupe=f"intro_missing:{deal.id}")
    brief, highlights = reading.brief, reading.highlights
    if brief or highlights:
        state.brief, state.highlights, state.brief_at = brief or state.brief, highlights or state.highlights, now
    if reading.attendees:
        state.attendees = reading.attendees
        await replies.add_attendees(session, deal, reading.attendees, now)
    if highlights and request.get("event") in (BOOKED, BRIEF_REFRESH):
        title = deal.name
        # With the meeting's time in it, so one that moved tells the rep about its new refresh too.
        when = f":{meeting_state.scheduled_at:%Y%m%d%H%M}" if meeting_state is not None else ""
        dedupe = f"highlights:{request.get('meeting_id') or deal.id}:{request.get('event')}{when}"
        await tell.bell(session, deal.assigned_to_id, BELL_BRIEF, f"Brief ready: {title}", highlights, deal.id, now, dedupe=dedupe, meeting_id=request.get("meeting_id"))
        await tell.highlights(session, deal, title, highlights, now, dedupe=dedupe, meeting_id=request.get("meeting_id"))
        if meeting_state is not None:
            meeting_state.highlights_sent_at = now
    if reading.reply is not None:
        await replies.handle(session, deal, state, meeting_state, reading.reply, now)
    await _agreed_next(session, deal, state, reading, request, now)
    return {"drafts": drafted, "documents": documents, "commitments": made_commitments}


def _the_one_written(output: dict[str, Any], key: str) -> dict[str, Any]:
    """An agent asked for one draft may still hand it back inside a list of them, or with its answer to a reply."""
    if output.get("body") is not None:
        return output
    reply = output.get("reply") if isinstance(output.get("reply"), dict) else {}
    found = [*(output.get("drafts") if isinstance(output.get("drafts"), list) else []), *contract.reply_drafts(reply)]
    drafts = [item for item in found if isinstance(item, dict) and item.get("body") is not None]
    return next((item for item in drafts if item.get("prompt_key") == key), drafts[0] if drafts else output)


async def _apply_single(session: AsyncSession, run: StudioRunRecord, deal: DealRecord, output: dict[str, Any], now: datetime) -> dict[str, int]:
    """One draft or one document rewritten by an agent (spec 33.11)."""
    request = run.request or {}
    key = str(request.get("prompt_key") or "")
    output = _the_one_written(output, key)
    draft = await session.get(_d, uuid.UUID(request["draft_id"])) if request.get("draft_id") else None
    document = await session.get(_doc, uuid.UUID(request["document_id"])) if request.get("document_id") else None
    if document is not None or output.get("content_markdown") or output.get("roi_model"):
        raw = {"documents": [{**output, "prompt_key": key}]} if output.get("content_markdown") else {"roi_model": output.get("roi_model")}
        return {"documents": await _save_documents(session, run, deal, raw, now, into=document)}
    if output.get("body") is None:
        if draft is not None:
            draft.drafting_run_id, draft.error = None, "The agent didn't write this one. Regenerate it, or write your own."
        return {"drafts": 0}
    item = {"to": draft.to_emails if draft is not None else request.get("to"), "cc": draft.cc_emails if draft is not None else request.get("cc"), **output, "prompt_key": key}
    if request.get("invite"):
        item.setdefault("invite", request.get("invite"))
    meeting_id = uuid.UUID(str(request["meeting_id"])) if request.get("meeting_id") else None
    commitment_id = uuid.UUID(str(request["commitment_id"])) if request.get("commitment_id") else None
    saved = await save_draft(session, run, deal, item, now, meeting_id=meeting_id, commitment_id=commitment_id, into=draft)
    if saved is not None and commitment_id:
        await commitments.reminder_written(session, commitment_id, saved.id, now)
    return {"drafts": 1 if saved is not None else 0}


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """End a run and take in what it wrote, once."""
    run.status, run.ended_at, run.error = status, now, error
    request = run.request or {}
    deal = await session.get(DealRecord, uuid.UUID(str(request["deal_id"]))) if request.get("deal_id") else None
    if deal is None or deal.deleted_at is not None:
        return
    if not output:
        await note_failure(session, run)
        return
    counts = await (_apply_single if run.job_slot in SINGLE_SLOTS else apply)(session, run, deal, output, now)
    run.counts = {**(run.counts or {}), **counts, "partial": partial}


async def note_failure(session: AsyncSession, run: StudioRunRecord) -> None:
    """Whatever was being rewritten shouldn't look as if it still is."""
    request = run.request or {}
    if request.get("draft_id"):
        draft = await session.get(_d, uuid.UUID(request["draft_id"]))
        if draft is not None:
            draft.drafting_run_id, draft.error = None, run.error or "The agent didn't write this one."
    if request.get("document_id"):
        document = await session.get(_doc, uuid.UUID(request["document_id"]))
        if document is not None:
            document.drafting_run_id, document.error = None, run.error or "The agent didn't write this one."
