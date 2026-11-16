"""The approval request page's endpoints: one request in full, a note, a linked document, a correction by whoever asked, and the admin's email test.

Reading and notes are for whoever may read the Approvals page (Finance included: they may read and add a note, and nothing else here). Linking a
document and correcting a request are for whoever asked and the people who run events. Answering stays the Approvals page's finance-safe endpoint.
When the email switch is on, each write queues one email to the approvers (``approval_email.notify``); with it off, nothing is queued. See gtm.platform.finance_access.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.events import approval_email, approval_reply, approval_request, config, finance
from gtm.modules.events.approval_schemas import ApprovalDocumentLink, ApprovalEdit, ApprovalNote, ApprovalRequest, EmailReplyTest, EmailReplyTestResult, EmailTestResult
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter()


@router.post("/approvals/email-test", response_model=EmailTestResult)
async def send_approval_email_test(session: DbSession, actor: CurrentActor) -> EmailTestResult:
    """An admin's check of the approval email: ONE sample email, to the admin's own address only. It works with the switch off, so it can be tried before anything is switched on."""
    if not actor.can("manage_sourcing"):
        raise Forbidden("Setting up events isn't part of your role.")
    queued = await approval_email.send_test(session, actor, utc_now_naive())
    await session.commit()
    return EmailTestResult(queued=queued, sent_to=actor.email, detail="Test queued. It goes within a minute, to you only.")


@router.post("/approvals/email-reply-test", response_model=EmailReplyTestResult)
async def try_an_email_reply(body: EmailReplyTest, session: DbSession, actor: CurrentActor) -> EmailReplyTestResult:
    """An admin's check of reply capture on a PASTED sample: runs the same matching and cleaning as the real thing and says what would be captured and why or why not.
    It reads no mailbox, writes nothing (no history line, no setting) and works with the switches off. Not on Finance's allow-list."""
    if not actor.can("manage_sourcing"):
        raise Forbidden("Setting up events isn't part of your role.")
    settings = await config.get(session)
    found = await approval_reply.judge(session, subject=body.subject, text=body.text, sender=body.from_email, settings=settings)
    hint = approval_reply.DECISION_HINT if found.decision_like else None
    line = f"Note by email from {found.user.name}: {found.text}" + (f" ({hint})" if hint else "") if found.outcome == "captured" and found.user else None
    return EmailReplyTestResult(outcome=found.outcome, detail=found.detail, approval_id=found.approval.id if found.approval else None, from_name=found.user.name if found.user else None, cleaned_text=found.text, hint=hint, switch_on=approval_reply.switch_on(settings), history_line=line)


@router.get("/approvals/{approval_id}", response_model=ApprovalRequest)
async def approval_request_detail(approval_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ApprovalRequest:
    """One request in full: what it is for, the amount, the vendor, who asked and when, its linked documents, who is still needed, and the one history."""
    finance.require_reader(actor)
    return await approval_request.one(session, approval_id, actor)


@router.post("/approvals/{approval_id}/notes", response_model=ApprovalRequest)
async def add_approval_note(approval_id: uuid.UUID, body: ApprovalNote, session: DbSession, actor: CurrentActor) -> ApprovalRequest:
    """A note by whoever asked, an owner or anyone who may read the page, before or after an answer. It never changes the request's status."""
    finance.require_reader(actor)
    now = utc_now_naive()
    row, text = await approval_request.add_note(session, approval_id, actor, text=body.text, now=now)
    await approval_email.notify(session, row, "note", actor, text, now)
    await session.commit()
    return await approval_request.one(session, approval_id, actor)


@router.post("/approvals/{approval_id}/documents", response_model=ApprovalRequest)
async def link_approval_document(approval_id: uuid.UUID, body: ApprovalDocumentLink, session: DbSession, actor: CurrentActor) -> ApprovalRequest:
    """Link a document the event already has, or add one by its Drive link (https only) and link it. Whoever asked and the people who run events; not Finance."""
    finance.require_reader(actor)
    now = utc_now_naive()
    row, doc = await approval_request.link_document(session, approval_id, actor, document_id=body.document_id, filename=body.filename, url=body.url, kind=body.kind, now=now)
    await approval_email.notify(session, row, "document", actor, f"Linked: {doc.filename}", now)
    await session.commit()
    return await approval_request.one(session, approval_id, actor)


@router.patch("/approvals/{approval_id}", response_model=ApprovalRequest)
async def correct_approval_request(approval_id: uuid.UUID, body: ApprovalEdit, session: DbSession, actor: CurrentActor) -> ApprovalRequest:
    """Whoever asked (or an admin) corrects the amount, currency, vendor or purpose while the request waits. Each change is a line in the history, before and after."""
    finance.require_reader(actor)
    now = utc_now_naive()
    row, changes = await approval_request.edit(session, approval_id, actor, body, now=now)
    if changes:
        await approval_email.notify(session, row, "change", actor, "; ".join(changes), now)
    await session.commit()
    return await approval_request.one(session, approval_id, actor)
