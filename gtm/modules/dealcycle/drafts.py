"""The Deal cycle tab's actions: edit, approve and send, skip, regenerate, and John or Rakesh's look at pricing (spec 33.3, 33.7)."""
from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import String, Text, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError, build_raw, plain_links, with_signature
from gtm.integrations.google_workspace import GoogleError, TokenSource, Workspace
from gtm.modules.dealcycle import acknowledge, copies, files as deal_files, guards, intake, ladder, reading, repoint, scheduled_hold, singles, store, tell
from gtm.modules.dealcycle.models import DealDocumentRecord, DealDraftRecord
from gtm.modules.dealcycle.vocabulary import APPROVED, DOC_APPROVED, DOC_PENDING, DOC_READY, DOC_SKIPPED, DRAFT, EMAIL, FAILED, INVITE, ITEM_DRAFT, NEEDS_PRICING, OPEN_DRAFTS, SENDING, SENT, SENT_GMAIL, SKIPPED
from gtm.modules.deals.models import DealRecord
from gtm.modules.linkedin_send import settings as linkedin_settings
from gtm.modules.outreach import own_mailbox, send_later
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.outbound import BLOCKED_NOTE, may_reach

logger = logging.getLogger(__name__)
_d = DealDraftRecord
_doc = DealDocumentRecord
_AGENT_SAID_PRICING = re.compile(r"contains_pricing\W+true", re.I)
_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("type", String), column("source", String), column("medium", String), column("content", Text), column("email_message_id", String), column("email_subject", String),
    column("email_from", String), column("email_to", Text), column("email_cc", Text), column("created_at"), column("metadata", JSONB), column("created_by_id", UUID(as_uuid=True)), column("contact_id", UUID(as_uuid=True)),
)  # fmt: skip
SEND_BATCH = 20
_STUCK = timedelta(minutes=15)


class CycleDraftEdit(BaseModel):
    subject: str | None = Field(default=None, max_length=500)
    body: str | None = Field(default=None, max_length=50_000)
    to: list[str] | None = Field(default=None, max_length=50)
    cc: list[str] | None = Field(default=None, max_length=50)
    attachments: list[dict[str, Any]] | None = Field(default=None, max_length=50)


class CycleRegenerate(BaseModel):
    instruction: str | None = Field(default=None, max_length=2000)


async def _deal_of(session: AsyncSession, deal_id: uuid.UUID) -> DealRecord:
    deal = await session.get(DealRecord, deal_id)
    if deal is None or deal.deleted_at is not None:
        raise NotFound("That deal isn't there any more.")
    return deal


def _may_act(actor: Actor, deal: DealRecord, sender: uuid.UUID | None) -> None:
    if actor.user_id not in (deal.assigned_to_id, deal.sdr_id, sender) and not actor.is_admin:
        raise Forbidden("Only the deal's AE or SDR can do this.")


async def _draft(session: AsyncSession, actor: Actor, draft_id: uuid.UUID) -> tuple[DealDraftRecord, DealRecord]:
    row = await session.get(_d, draft_id)
    if row is None:
        raise NotFound("That draft isn't there any more.")
    deal = await _deal_of(session, row.deal_id)
    _may_act(actor, deal, row.sender_id)
    acknowledge.refuse(actor, row, deal)
    return row, deal


async def edit(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, body: CycleDraftEdit, now: datetime) -> DealDraftRecord:
    """A changed draft is looked at again: a price added or moved needs John or Rakesh, whatever they'd seen before."""
    row, deal = await _draft(session, actor, draft_id)
    await repoint.repoint(session, row, deal, now)
    if row.status not in OPEN_DRAFTS:
        raise Conflict("It's already gone, or been skipped.")
    if body.subject is not None:
        row.subject = body.subject.strip() or None
    if body.body is not None:
        # Saving what the card showed, which was the draft tidied, isn't a rep changing it.
        shown = (await reading.check_draft(session, row)).text
        row.edited = row.edited or body.body.strip() not in ((row.body or "").strip(), shown.strip())
        row.body = body.body
    if body.to is not None:
        row.to_emails = [email.strip().lower() for email in body.to if "@" in email]
    if body.cc is not None:
        row.cc_emails = await copies.without_sender(session, row.sender_id, body.cc)
    if body.attachments is not None:
        made_here = frozenset(url for url in (await session.scalars(select(_doc.url).where(_doc.deal_id == deal.id, _doc.url.is_not(None)))).all())
        wanted = [item for item in body.attachments if isinstance(item, dict)]
        links, flags = await guards.clean_attachments(session, [item for item in wanted if not deal_files.is_file(item)], made_here=made_here)
        held, file_flags = await deal_files.keep(session, deal.id, [item for item in wanted if deal_files.is_file(item)])
        before = {one for item in row.attachments or [] for one in deal_files.keys(item)}
        row.attachments = [*links, *held]  # this list is exactly what goes
        now_on = {one for item in row.attachments for one in deal_files.keys(item)}
        # What the rep took off stays off: a later run or a regenerate doesn't put it back, and putting it on again lifts that.
        row.removed_attachments = sorted(({*(row.removed_attachments or []), *(before - now_on)}) - now_on)
        row.flags = list(dict.fromkeys([*(row.flags or []), *flags, *file_flags]))
    pricing = guards.mentions_pricing(row.subject, row.body, *[item["name"] for item in row.attachments or []])
    row.pricing_required = pricing or row.pricing_required
    if row.pricing_required:
        row.pricing_first_by_id, row.pricing_first_at, row.pricing_approved_by_id, row.pricing_approved_at, row.status = None, None, None, None, NEEDS_PRICING
        await intake._pricing_needed(session, deal, f'"{row.subject or row.prompt_key}"', now, f"pricing:{row.id}:{now:%Y%m%d%H%M}")
    row.updated_at = now
    await ladder.touch(session, ITEM_DRAFT, str(row.id), now)
    await session.commit()
    return row


async def _pass_pricing(session: AsyncSession, actor: Actor, row: Any, title: str, now: datetime) -> bool:
    """John looks first, and Rakesh gives the final approval. Rakesh can give it without waiting, so a price isn't stuck if John's away. True once it has it."""
    approvers = store.approvers_in_order(await store.settings_of(session))
    email = actor.email.lower()
    if email not in approvers:
        raise Forbidden("Only John or Rakesh can approve pricing.")
    if email == approvers[-1]:
        row.pricing_approved_by_id, row.pricing_approved_at, row.updated_at = actor.user_id, now, now
        return True
    if row.pricing_first_at is not None:
        raise Conflict("You've approved this already. It's waiting on the final approval.")
    row.pricing_first_by_id, row.pricing_first_at, row.updated_at = actor.user_id, now, now
    deal = await session.get(DealRecord, row.deal_id)
    if deal is not None:
        await intake.tell_approver(session, deal, approvers[-1:], f"{actor.name} has approved the pricing in {title}. Yours is the final approval.", now, f"pricing-final:{row.id}:{now:%Y%m%d%H%M}")
    return False


async def release_false_pricing(session: AsyncSession, now: datetime) -> int:
    """Held for pricing by a rule that's since been narrowed, as "Projects per year" was, with nobody having passed it yet: it goes back to the rep.

    What still reads like a price stays held, as does what the agent itself said has one. That isn't kept on the draft, so it's read from the run that wrote it, and with no run to read it stays held.
    """
    rows = (await session.scalars(select(_d).where(_d.status == NEEDS_PRICING, _d.pricing_first_by_id.is_(None), _d.pricing_approved_by_id.is_(None), _d.run_id.is_not(None)))).all()
    released = 0
    for row in rows:
        if guards.mentions_pricing(row.subject, row.body, *[item.get("name") for item in row.attachments or [] if isinstance(item, dict)]):
            continue
        output = await session.scalar(select(StudioRunRecord.output).where(StudioRunRecord.id == row.run_id))
        if not output or _AGENT_SAID_PRICING.search(json.dumps(output)):
            continue
        row.status, row.pricing_required, row.updated_at = DRAFT, False, now
        await tell.clear_bells(session, f"pricing:{row.id}", now)
        await ladder.touch(session, ITEM_DRAFT, str(row.id), now)
        released += 1
    await session.commit()
    return released


async def approve_pricing(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DealDraftRecord:
    row = await session.get(_d, draft_id)
    if row is None:
        raise NotFound("That draft isn't there any more.")
    if row.status != NEEDS_PRICING:
        raise Conflict("It isn't waiting on pricing.")
    if await _pass_pricing(session, actor, row, f'"{row.subject or row.prompt_key}"', now):
        row.status = DRAFT
        await tell.clear_bells(session, f"pricing:{row.id}", now)
    await ladder.touch(session, ITEM_DRAFT, str(row.id), now)
    await session.commit()
    return row


async def _reads_right(session: AsyncSession, row: DealDraftRecord) -> None:
    """A stored draft takes the safe fixes. A rep's own words are never changed for them, and what stops them comes back to fix."""
    checked = await reading.check_draft(session, row)
    if stops := (checked.stops if row.edited else checked.stops_after_fix):
        raise Unprocessable(stops[0])
    if not row.edited:
        row.body = row.generated_body = checked.text


async def approve(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime, send_after: datetime | None = None) -> DealDraftRecord:
    """A rep's click is the only thing that sends anything (rule 1). The worker sends it within a minute, from their own inbox, or at the time they picked (Send later)."""
    row, deal = await _draft(session, actor, draft_id)
    later = send_later.when(send_after, now)
    if later is not None and row.channel != EMAIL:
        raise Unprocessable("Send later is for emails.")
    await linkedin_settings.stop_if_out_of_date(session, actor.user_id)
    # It goes from whoever sends it now, whoever it was written for.
    await repoint.repoint(session, row, deal, now)
    repoint.must_have_sender(row)
    if row.status == NEEDS_PRICING:
        raise Conflict("This one has pricing in it, so John or Rakesh has to approve it first.")
    if row.status != DRAFT:
        raise Conflict("It's already gone, or been skipped.")
    if row.drafting_run_id:
        raise Conflict("It's still being rewritten, so what's showing is about to change.")
    if row.channel == EMAIL and (not row.to_emails or not (row.body or "").strip()):
        raise Unprocessable("It needs someone to go to, and some words.")
    if row.channel == EMAIL:
        await _reads_right(session, row)
        try:
            await deal_files.to_attach(session, row.deal_id, row.attachments)
        except GoogleError as error:
            raise Unprocessable(str(error)) from error
    row.status, row.approved_by_id, row.approved_at, row.error, row.updated_at, row.send_after = APPROVED, actor.user_id, now, None, now, later
    await ladder.resolve(session, ITEM_DRAFT, str(row.id), now)
    await session.commit()
    return row


async def cancel_send_later(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DealDraftRecord:
    """Take back an approval that hasn't gone yet: it's a draft again, and the rep can change it, approve it for another time or send it now."""
    row, _ = await _draft(session, actor, draft_id)
    if row.status != APPROVED or row.send_after is None:
        raise Conflict("It isn't waiting for a time you picked, so there's nothing to cancel. If it's already going, it's too late.")
    row.status, row.approved_by_id, row.approved_at, row.send_after, row.updated_at = DRAFT, None, None, None, now
    await ladder.touch(session, ITEM_DRAFT, str(row.id), now)
    await session.commit()
    return row


async def skip(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DealDraftRecord:
    row, _ = await _draft(session, actor, draft_id)
    if row.status in (SENT, SENDING):
        raise Conflict("It's already gone.")
    row.status, row.updated_at = SKIPPED, now
    await ladder.resolve(session, ITEM_DRAFT, str(row.id), now)
    await tell.clear_bells(session, f"pricing:{row.id}", now)
    await session.commit()
    return row


async def reopen(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DealDraftRecord:
    """An email from the rep's mailbox took it as done (dealcycle.emails), and it wasn't: it's waiting again, with a fresh clock."""
    row, _ = await _draft(session, actor, draft_id)
    if row.status not in (SENT_GMAIL, "resolved"):
        raise Conflict("Only a draft that something took as done can be reopened.")
    row.status = NEEDS_PRICING if row.pricing_required and row.pricing_approved_at is None else DRAFT
    row.cleared_by_activity_id, row.resolved_reason, row.resolved_activity_id, row.updated_at = None, None, None, now  # resolved_at stays: only what happens after a reopen can clear it again (rep_acted)
    await session.commit()
    return row


async def regenerate(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, body: CycleRegenerate, now: datetime) -> DealDraftRecord:
    row, deal = await _draft(session, actor, draft_id)
    if row.status not in OPEN_DRAFTS and row.status != FAILED:
        raise Conflict("It's already gone, or been skipped.")
    if row.drafting_run_id:
        raise Conflict("It's already being rewritten.")
    run = await singles.queue(session, deal, row.prompt_key, now, instruction=body.instruction, started_by=actor.user_id, extra={"draft_id": str(row.id), **({"meeting_id": str(row.meeting_id)} if row.meeting_id else {}), "to": row.to_emails, "cc": row.cc_emails})
    if run is None:
        raise Conflict("The deal cycle's single-item agent isn't set up. An admin can add its ID in Settings → Agents & Workflows.")
    row.drafting_run_id, row.updated_at = run.id, now
    await ladder.touch(session, ITEM_DRAFT, str(row.id), now)
    await session.commit()
    return row


async def _document(session: AsyncSession, actor: Actor, document_id: uuid.UUID) -> tuple[DealDocumentRecord, DealRecord]:
    row = await session.get(_doc, document_id)
    if row is None:
        raise NotFound("That document isn't there any more.")
    deal = await _deal_of(session, row.deal_id)
    _may_act(actor, deal, row.owner_id)
    return row, deal


async def approve_document(session: AsyncSession, actor: Actor, document_id: uuid.UUID, now: datetime) -> DealDocumentRecord:
    """Approved, it goes on the deal's waiting follow-up as an attachment. It's still the AE who sends that."""
    row, deal = await _document(session, actor, document_id)
    if row.status != DOC_READY:
        raise Conflict("It isn't ready to approve.")
    if row.pricing_required and not row.pricing_approved_at:
        raise Conflict("This one has pricing in it, so John or Rakesh has to approve it first.")
    row.status, row.approved_by_id, row.approved_at, row.updated_at = DOC_APPROVED, actor.user_id, now, now
    await ladder.resolve(session, ITEM_DRAFT, str(row.id), now)
    follow_up = await session.scalar(select(_d).where(_d.deal_id == deal.id, _d.prompt_key == "deal.mom", _d.status.in_(OPEN_DRAFTS)).order_by(_d.created_at.desc()).limit(1))
    if follow_up is not None and row.url and row.url not in (follow_up.removed_attachments or []) and not any(item.get("url") == row.url for item in follow_up.attachments or []):
        follow_up.attachments = [*(follow_up.attachments or []), {"name": row.title, "url": row.url, "reason": "A document you approved for this deal."}]
    await session.commit()
    return row


async def skip_document(session: AsyncSession, actor: Actor, document_id: uuid.UUID, now: datetime) -> DealDocumentRecord:
    row, _ = await _document(session, actor, document_id)
    row.status, row.updated_at = DOC_SKIPPED, now
    await ladder.resolve(session, ITEM_DRAFT, str(row.id), now)
    await session.commit()
    return row


async def approve_document_pricing(session: AsyncSession, actor: Actor, document_id: uuid.UUID, now: datetime) -> DealDocumentRecord:
    row = await session.get(_doc, document_id)
    if row is None:
        raise NotFound("That document isn't there any more.")
    await _pass_pricing(session, actor, row, f'"{row.title}"', now)
    await session.commit()
    return row


async def regenerate_document(session: AsyncSession, actor: Actor, document_id: uuid.UUID, body: CycleRegenerate, now: datetime) -> DealDocumentRecord:
    row, deal = await _document(session, actor, document_id)
    if row.drafting_run_id:
        raise Conflict("It's already being rewritten.")
    run = await singles.queue(session, deal, row.prompt_key, now, instruction=body.instruction, started_by=actor.user_id, extra={"document_id": str(row.id)})
    if run is None:
        raise Conflict("The deal cycle's single-item agent isn't set up. An admin can add its ID in Settings → Agents & Workflows.")
    row.drafting_run_id, row.status, row.edited, row.error, row.updated_at = run.id, DOC_PENDING if row.kind != "roi_model" else row.status, False, None, now
    await session.commit()
    return row


def _with_attachments(row: DealDraftRecord, attached: set[str] = frozenset()) -> str:
    # What the body already links to isn't listed again, and a file that goes as a real attachment isn't a link.
    links = [f"- [{item.get('name')}]({item.get('url')})" for item in row.attachments or [] if item.get("url") and item["url"] not in (row.body or "") and str(item.get("document_id") or "") not in attached]
    return f"{row.body or ''}\n\n" + "\n".join(links) if links else (row.body or "")


async def _first_contact(session: AsyncSession, row: DealDraftRecord) -> uuid.UUID | None:
    """Who it went to, so it's on their record too. Their own account's person, if two share an address."""
    addresses = [email.strip().lower() for email in row.to_emails or [] if email]
    if not addresses:
        return None
    company = await session.scalar(select(DealRecord.company_id).where(DealRecord.id == row.deal_id))
    rows = (await session.execute(select(ProspectRecord.id, ProspectRecord.company_id).where(func.lower(ProspectRecord.email).in_(addresses)))).all()
    return next((found.id for found in rows if found.company_id == company), rows[0].id if rows else None)


async def _record(session: AsyncSession, row: DealDraftRecord, sender: str, message_id: str | None, thread_id: str | None, now: datetime) -> None:
    await session.execute(_activities.insert().values(
        id=uuid.uuid4(), deal_id=row.deal_id, contact_id=await _first_contact(session, row), type="email", source="deal_cycle", medium="email", content=plain_links(row.body or ""), email_message_id=message_id, email_subject=row.subject, email_from=sender, email_to=", ".join(row.to_emails or []), email_cc=", ".join(row.cc_emails or []),
        created_at=now, metadata={"gmail_thread_id": thread_id, "synced_by_email": sender, "prompt_key": row.prompt_key, "prompt_version": row.prompt_version}, created_by_id=row.sender_id,
    ))  # fmt: skip
    deal = await session.get(DealRecord, row.deal_id)
    if deal is not None:
        deal.last_activity_at = now


async def _send_email(session: AsyncSession, row: DealDraftRecord, gmail: Gmail, tokens: TokenSource, now: datetime) -> None:
    # Their main mailbox, the same one the token below is for. Never an outreach inbox.
    sender = (await own_mailbox.main_addresses(session, [row.sender_id])).get(row.sender_id)
    name = await session.scalar(select(UserRecord.name).where(UserRecord.id == row.sender_id))
    if not sender:
        raise GoogleError("They have no Google inbox connected. Connect it in Settings, then approve this again.")
    checked = await reading.check_draft(session, row)
    if stops := (checked.stops if row.edited else checked.stops_after_fix):
        raise GoogleError(stops[0])
    if not row.edited:
        row.body = checked.text
    row.cc_emails = await copies.without_sender(session, row.sender_id, row.cc_emails)
    files, attached = await deal_files.to_attach(session, row.deal_id, row.attachments)  # a plain refusal here, before anything is sent
    raw = build_raw(from_email=sender, from_name=name, to=", ".join(row.to_emails), cc=", ".join(row.cc_emails or []) or None, subject=row.subject or "", body=with_signature(_with_attachments(row, attached), (await own_mailbox.main_signatures(session, [row.sender_id])).get(row.sender_id)), in_reply_to=row.in_reply_to, files=files)
    token = await tokens.access_token(row.sender_id)
    sent = await gmail.send(token, raw, row.thread_id)
    row.gmail_thread_id, row.gmail_message_id = sent.get("threadId"), await gmail.rfc_message_id(token, sent["id"])
    await _record(session, row, sender, row.gmail_message_id, row.gmail_thread_id, now)


async def _send_invite(row: DealDraftRecord, google: Workspace) -> None:
    invite = row.invite or {}
    zone = {"timeZone": invite["time_zone"]} if invite.get("time_zone") else {}
    body = {"summary": invite.get("title") or row.subject, "start": {"dateTime": invite.get("start"), **zone}, "end": {"dateTime": invite.get("end"), **zone}, "attendees": [{"email": email} for email in invite.get("attendees") or row.to_emails or []]}
    try:
        await google.save_event(row.sender_id, invite.get("event_id"), body)
    except GoogleError as error:
        # Accounts connected before the deal cycle can read calendars but not change them.
        if error.status in (401, 403):
            raise GoogleError("Google won't let the CRM change this calendar yet. Reconnect Google in Settings, then approve this again.", status=error.status) from error
        raise


async def run_sends(session: AsyncSession, gmail: Gmail, google: Workspace, tokens: TokenSource, now: datetime) -> dict[str, int]:
    """What reps have approved. Outside production, only allowlisted addresses, so a copy of production's data can't email anyone real."""
    stuck = now - _STUCK
    await scheduled_hold.hold_replied(session, now)
    for row in (await session.scalars(select(_d).where(_d.status == SENDING, _d.updated_at < stuck))).all():
        # A worker died mid-send. It may have gone, so a person decides.
        row.status, row.error = FAILED, "This may or may not have gone: the send didn't finish. Check your Sent folder."
    rows = (await session.scalars(select(_d).where(_d.status == APPROVED, or_(_d.send_after.is_(None), _d.send_after <= now)).order_by(_d.approved_at).limit(SEND_BATCH).with_for_update(skip_locked=True))).all()
    for row in rows:
        row.status, row.updated_at = SENDING, now
    await session.commit()
    sent = failed = 0
    for row in rows:
        deal = await session.get(DealRecord, row.deal_id)
        if deal is not None:
            # Never from the mailbox of someone who's no longer the deal's AE or SDR.
            await repoint.repoint(session, row, deal, now)
        everyone = [*(row.to_emails or []), *(row.cc_emails or [])]
        blocked = await session.scalar(select(ProspectRecord.email).where(ProspectRecord.do_not_contact.is_(True), ProspectRecord.email.in_(row.to_emails or [""])).limit(1))
        if blocked:
            row.status, row.error = FAILED, f"Not sent: {blocked} has asked not to be contacted."
            failed += 1
        elif not all(may_reach(email) for email in everyone):
            row.status, row.error = FAILED, BLOCKED_NOTE
            failed += 1
        elif row.sender_id is None:
            row.status, row.error = FAILED, repoint.NOBODY
            failed += 1
        else:
            try:
                if row.channel == INVITE:
                    await _send_invite(row, google)
                else:
                    await _send_email(session, row, gmail, tokens, now)
                row.status, row.sent_at, row.error = SENT, now, None
                sent += 1
            except (GmailError, GoogleError) as error:
                logger.warning("A deal cycle send failed: %s", error)
                row.status, row.error = FAILED, str(error)
                failed += 1
        row.updated_at = now
        await session.commit()
    return {"sent": sent, "failed": failed}
