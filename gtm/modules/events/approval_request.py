"""The approval request page: one request in full, a note, a document linked to it, and a correction by whoever asked. Sends nothing itself
(the email, when its switch is on, is gtm/modules/events/approval_email.py, called by the endpoints after these)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import approval_activity, approvals, detail, documents, finance
from gtm.modules.events.approval_schemas import ApprovalEdit, ApprovalRequest
from gtm.modules.events.models import EventApprovalActivityRecord, EventApprovalDocumentRecord, EventApprovalRecord, EventDocumentRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import ADMIN_ROLES


async def _row(session: AsyncSession, approval_id: uuid.UUID) -> EventApprovalRecord:
    row = await session.get(EventApprovalRecord, approval_id)
    if row is None:
        raise NotFound("That approval doesn't exist.")
    return row


def may_link(row: EventApprovalRecord, actor: Actor) -> bool:
    """Whoever asked, and the people who run events. Finance only reads, comments and notes."""
    return actor.user_id == row.requested_by_id or actor.can("manage_events") or actor.can("manage_sourcing")


def may_edit(row: EventApprovalRecord, actor: Actor) -> bool:
    return row.status in (approvals.WAITING, approvals.MORE_INFO) and (actor.user_id == row.requested_by_id or actor.role in ADMIN_ROLES)


async def linked_documents(session: AsyncSession, approval_id: uuid.UUID) -> list[EventDocumentRecord]:
    ids = list((await session.scalars(select(EventApprovalDocumentRecord.document_id).where(EventApprovalDocumentRecord.approval_id == approval_id).order_by(EventApprovalDocumentRecord.at))).all())
    found = {d.id: d for d in (await session.scalars(select(EventDocumentRecord).where(EventDocumentRecord.id.in_(ids)))).all()} if ids else {}
    return [found[i] for i in ids if i in found]


async def one(session: AsyncSession, approval_id: uuid.UUID, actor: Actor) -> ApprovalRequest:
    row = await _row(session, approval_id)
    base = await finance.one(session, approval_id, actor)
    linked = await linked_documents(session, approval_id)
    taken = {d.id for d in linked}
    available = [d for d in await documents.listing(session, row.event_id) if d.id not in taken]
    names = await detail.names_of(session, {row.requested_by_id} | {d.decided_by.id for d in base.decisions if d.decided_by} | {a for a in (await session.scalars(select(EventApprovalActivityRecord.by_id).where(EventApprovalActivityRecord.approval_id == row.id))).all()})
    typed = row.vendor or None
    return ApprovalRequest(
        id=row.id, event=base.event, kind=row.kind, status=row.status, mode=row.mode or "sequence", purpose=row.description, note=row.note, amount_cents=row.amount_cents, currency=row.currency,
        vendor=typed or base.event.organiser, vendor_is_default=typed is None and bool(base.event.organiser), requested_by=base.requested_by, created_at=row.created_at, decided_at=row.decided_at, outcome=row.outcome,
        still_needed=base.still_needed, decisions=base.decisions, can_decide=base.can_decide, linked_documents=[detail.document_view(d) for d in linked], available_documents=[detail.document_view(d) for d in available],
        history=await approval_activity.history(session, row, names), can_note=True, can_link=may_link(row, actor), can_edit=may_edit(row, actor),
    )  # fmt: skip


async def add_note(session: AsyncSession, approval_id: uuid.UUID, actor: Actor, *, text: str, now: datetime) -> tuple[EventApprovalRecord, str]:
    """A note by the requester, an owner or anyone who may read the page, before or after the answer. It never changes the status. The caller commits."""
    row = await _row(session, approval_id)
    text = (text or "").strip()
    if not text:
        raise Unprocessable("Write the note.")
    await approval_activity.record(session, row, "note", text, actor.user_id, now)
    return row, text


async def link_document(session: AsyncSession, approval_id: uuid.UUID, actor: Actor, *, document_id: uuid.UUID | None, filename: str | None, url: str | None, kind: str | None, now: datetime) -> tuple[EventApprovalRecord, EventDocumentRecord]:
    """Link a document the event already has, or add one by its Drive link (the event's document rules: https only) and link that. The caller commits."""
    row = await _row(session, approval_id)
    if not may_link(row, actor):
        raise Forbidden("Only whoever asked, or the people who run events, can link a document.")
    if document_id is not None:
        doc = await session.get(EventDocumentRecord, document_id)
        if doc is None or doc.event_id != row.event_id or doc.archived_at is not None:
            raise NotFound("That document isn't one of this event's.")
    else:
        doc = await documents.link(session, row.event_id, kind=kind or "", filename=filename or "", url=url or "", drive_file_id=None, content_type=None, user_id=actor.user_id, by_name=actor.name, now=now, workspace=row.workspace)
    if await session.scalar(select(EventApprovalDocumentRecord.id).where(EventApprovalDocumentRecord.approval_id == row.id, EventApprovalDocumentRecord.document_id == doc.id)):
        raise Unprocessable("That document is already linked to this request.")
    session.add(EventApprovalDocumentRecord(id=uuid.uuid4(), approval_id=row.id, document_id=doc.id, linked_by_id=actor.user_id, at=now, workspace=row.workspace))
    await approval_activity.record(session, row, "document", doc.filename, actor.user_id, now, {"document_id": str(doc.id), "url": doc.drive_web_view_link})
    return row, doc


def _money(cents: int | None, currency: str) -> str:
    return "none" if cents is None else f"{cents / 100:,.2f} {currency}"


async def edit(session: AsyncSession, approval_id: uuid.UUID, actor: Actor, body: ApprovalEdit, *, now: datetime) -> tuple[EventApprovalRecord, list[str]]:
    """Whoever asked (or an admin) corrects the amount, currency, vendor or purpose while it still waits. Each changed field is one history line, before and after.
    Changing the amount or currency after someone said yes resets those yes answers (they stay as history, they no longer count); the vendor and the purpose never do. The caller commits."""
    row = await approvals._locked(session, approval_id)
    if not may_edit(row, actor):
        raise Forbidden("Only whoever asked, or an admin, can change a request, and only while it is waiting.")
    sent, changes = body.model_fields_set, []
    before_money = _money(row.amount_cents, row.currency)
    money_changed = []
    if "amount_cents" in sent and body.amount_cents is not None and body.amount_cents != row.amount_cents:
        changes.append(("amount_cents", f"Amount: {_money(row.amount_cents, row.currency)} -> {_money(body.amount_cents, row.currency)}", row.amount_cents, body.amount_cents))
        row.amount_cents = body.amount_cents
        money_changed.append("amount")
    if "currency" in sent and body.currency and body.currency.upper() != row.currency:
        new = body.currency.upper()
        changes.append(("currency", f"Currency: {row.currency} -> {new}", row.currency, new))
        row.currency = new
        money_changed.append("currency")
    if "vendor" in sent and (body.vendor or "").strip() != (row.vendor or ""):
        new = (body.vendor or "").strip() or None
        changes.append(("vendor", f"Vendor: {row.vendor or 'the event organiser'} -> {new or 'the event organiser'}", row.vendor, new))
        row.vendor = new
    if "description" in sent and (body.description or "").strip() != (row.description or ""):
        new = (body.description or "").strip() or None
        if row.kind == "expense" and not new:
            raise Unprocessable("Say what the money is for.")
        changes.append(("description", f"Purpose: {row.description or 'none'} -> {new or 'none'}", row.description, new))
        row.description = new
    for field, text, before, after in changes:
        await approval_activity.record(session, row, "change", text, actor.user_id, now, {"field": field, "from": before, "to": after})
    texts = [text for _, text, _, _ in changes]
    if money_changed:  # money-safety: a changed amount or currency voids the yes answers already given (nothing is deleted; see approvals.reset_yes_answers)
        reset = f"{' and '.join(money_changed)} changed from {before_money} to {_money(row.amount_cents, row.currency)}: approvals reset"
        if await approvals.reset_yes_answers(session, row, actor.user_id, reset, now):
            texts.insert(0, reset)
    return row, texts
