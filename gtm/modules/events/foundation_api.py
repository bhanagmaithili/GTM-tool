"""The event page's endpoints: stage moves, approvals, documents, checklist, payables (read only) and the weekly status. Sends nothing."""
from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, status

from gtm.modules.events import approval_email, approvals, checklist, checklist_run, config, detail, documents, escalation, slot_status, summary
from gtm.modules.events import stages as stage_rules
from gtm.modules.events import vocabulary as v
from gtm.modules.events.escalation_schemas import EscalationChange, EscalationView
from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.modules.events.schemas import (
    ApprovalAnswer, ApprovalAsk, ApprovalComment, ApprovalDecide, ApprovalView, CostLimit, ChecklistItemChange, ChecklistItemNew, ItemComment, ChecklistItemView, DocumentLink, DocumentView, EventConfig, EventConfigChange, EventDetail,
    EventStatusSummary, MemberFunction, PayableView, StatusMove,
)  # fmt: skip
from gtm.modules.events.slot_schemas import ChecklistSuggestion, ChecklistSuggestions, ChecklistTailorStarted, SlotStatus
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

router = APIRouter()


def _may_edit(actor: Actor) -> None:
    if not (actor.can("manage_events") or actor.can("manage_sourcing")):
        raise Forbidden("Working on events isn't part of your role.")


async def _event(session: DbSession, event_id: uuid.UUID) -> EventRecord:
    found = await session.get(EventRecord, event_id)
    if found is None:
        raise NotFound("That event doesn't exist.")
    return found


async def _detail(session: DbSession, event_id: uuid.UUID, actor: Actor) -> EventDetail:
    # The checklist item is the source of truth: completing a My day task does not close it.
    return await detail.build(session, event_id, actor, utc_now_naive().date())


def _cost_limit_view(stored: dict | None) -> CostLimit:
    return CostLimit(amount=Decimal(stored["amount"]), currency=stored.get("currency")) if stored and stored.get("amount") else CostLimit()


def _config_view(stored: dict) -> EventConfig:
    return EventConfig(approval_chain=stored["approval_chain"], approval_mode=stored["approval_mode"], tasks_enabled=stored["tasks_enabled"], approval_email_enabled=bool(stored["approval_email_enabled"]), approval_email_cc=[uuid.UUID(str(u)) for u in stored["approval_email_cc"]], approval_email_reply_capture_enabled=bool(stored["approval_email_reply_capture_enabled"]), lead_end_statuses=config.lead_end_statuses(stored), cost_per_meeting_limit=_cost_limit_view(stored.get("cost_per_meeting_limit")), post_review_reviewers=[uuid.UUID(str(u)) for u in stored.get("post_review_reviewers", [])], **config.fit_thresholds(stored))


@router.get("/config", response_model=EventConfig)
async def get_event_config(session: DbSession, _actor: CurrentActor) -> EventConfig:
    """The approval order and the task switch (both empty or off until set up)."""
    return _config_view(await config.get(session))


@router.get("/slot-status", response_model=list[SlotStatus])
async def get_event_slot_status(session: DbSession, _actor: CurrentActor) -> list[SlotStatus]:
    """Which of the eight event agents are set up (on, with an agent ID). Read-only: the buttons use it to say why they are disabled."""
    return await slot_status.statuses(session)


@router.put("/config", response_model=EventConfig)
async def save_event_config(body: EventConfigChange, session: DbSession, actor: CurrentActor) -> EventConfig:
    if not actor.can("manage_sourcing"):
        raise Forbidden("Setting up events isn't part of your role.")
    chain = {kind: [step.model_dump(exclude_none=True) for step in steps] for kind, steps in body.approval_chain.items()} if body.approval_chain is not None else None
    return _config_view(await config.save(session, actor.user_id, approval_chain=chain, approval_mode=body.approval_mode, tasks_enabled=body.tasks_enabled, now=utc_now_naive(), lead_end_statuses=body.lead_end_statuses, approval_email_enabled=body.approval_email_enabled, approval_email_cc=body.approval_email_cc, approval_email_reply_capture_enabled=body.approval_email_reply_capture_enabled, cost_per_meeting_limit=body.cost_per_meeting_limit.model_dump() if body.cost_per_meeting_limit is not None else None, fit_thresholds_change={k: getattr(body, k) for k in v.FIT_THRESHOLDS}, post_review_reviewers=body.post_review_reviewers))


@router.get("/escalation", response_model=EscalationView)
async def get_event_escalation(session: DbSession, _actor: CurrentActor) -> EscalationView:
    """Who hears about an overdue event item, and after how many days (the checklist_overdue alert's settings). Also says whether that alert is on."""
    return await escalation.view(session)


@router.put("/escalation", response_model=EscalationView)
async def save_event_escalation(body: EscalationChange, session: DbSession, actor: CurrentActor) -> EscalationView:
    """Save the ladder's days and people. Never switches the alert on or off, and sends nothing."""
    if not actor.can("manage_sourcing"):
        raise Forbidden("Setting up events isn't part of your role.")
    return await escalation.save(session, actor.user_id, body)


@router.put("/members/{user_id}/function", status_code=status.HTTP_204_NO_CONTENT)
async def set_member_function(user_id: uuid.UUID, body: MemberFunction, session: DbSession, actor: CurrentActor) -> None:
    """A member's functions (any of events, content, seo_aeo, demand_gen, abm), which route the checklist's tasks."""
    if not actor.can("manage_users"):
        raise Forbidden("Only people who manage teammates set a function.")
    user = await session.get(UserRecord, user_id)
    if user is None:
        raise NotFound("That teammate doesn't exist.")
    user.function = list(dict.fromkeys(body.functions))
    await session.commit()


@router.get("/{event_id}/detail", response_model=EventDetail)
async def event_detail(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EventDetail:
    return await _detail(session, event_id, actor)


@router.post("/{event_id}/status", response_model=EventDetail)
async def move_event_status(event_id: uuid.UUID, body: StatusMove, session: DbSession, actor: CurrentActor) -> EventDetail:
    """One stage forward (or back with a reason). Confirmed needs a finance approval and the agreement; a stage can't close with a required checklist item open."""
    _may_edit(actor)
    await stage_rules.move(session, await _event(session, event_id), body.to_status, actor.user_id, utc_now_naive(), reason=body.reason)
    await session.commit()
    return await _detail(session, event_id, actor)


@router.get("/{event_id}/status-summary", response_model=EventStatusSummary)
async def event_status_summary(event_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> EventStatusSummary:
    """Done, open and overdue by stage, and the approvals still waiting. Computed now; nothing is sent."""
    return EventStatusSummary(**await summary.of(session, await _event(session, event_id), utc_now_naive().date()))


@router.get("/{event_id}/approvals", response_model=list[ApprovalView])
async def list_event_approvals(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[ApprovalView]:
    await _event(session, event_id)
    return (await _detail(session, event_id, actor)).approvals


@router.post("/{event_id}/approvals", response_model=EventDetail, status_code=status.HTTP_201_CREATED)
async def ask_event_approval(event_id: uuid.UUID, body: ApprovalAsk, session: DbSession, actor: CurrentActor) -> EventDetail:
    _may_edit(actor)
    now = utc_now_naive()
    row = await approvals.request(session, await _event(session, event_id), actor, kind=body.kind, amount_cents=body.amount_cents, currency=body.currency, description=body.description, note=body.note, now=now, vendor=body.vendor)
    await approval_email.notify(session, row, "ask", actor, body.note or body.description, now)
    await session.commit()
    return await _detail(session, event_id, actor)


async def _approval_event(session: DbSession, approval_id: uuid.UUID) -> uuid.UUID:
    row = await session.get(EventApprovalRecord, approval_id)
    if row is None:
        raise NotFound("That approval doesn't exist.")
    return row.event_id


@router.post("/approvals/{approval_id}/decide", response_model=EventDetail)
async def decide_event_approval(approval_id: uuid.UUID, body: ApprovalDecide, session: DbSession, actor: CurrentActor) -> EventDetail:
    event_id = await _approval_event(session, approval_id)
    await approvals.decide(session, approval_id, actor, decision=body.decision, reason=body.reason, now=utc_now_naive())
    await session.commit()
    return await _detail(session, event_id, actor)


@router.post("/approvals/{approval_id}/comment", response_model=EventDetail)
async def comment_on_event_approval(approval_id: uuid.UUID, body: ApprovalComment, session: DbSession, actor: CurrentActor) -> EventDetail:
    """A note on the request by anyone who may ask for one. It is not a yes or a no and changes nothing about the status."""
    _may_edit(actor)
    event_id = await _approval_event(session, approval_id)
    now = utc_now_naive()
    row = await approvals.comment(session, approval_id, actor, text=body.text, now=now)
    await approval_email.notify(session, row, "comment", actor, body.text, now)
    await session.commit()
    return await _detail(session, event_id, actor)


@router.post("/approvals/{approval_id}/answer", response_model=EventDetail)
async def answer_event_approval(approval_id: uuid.UUID, body: ApprovalAnswer, session: DbSession, actor: CurrentActor) -> EventDetail:
    event_id = await _approval_event(session, approval_id)
    await approvals.answer_more_info(session, approval_id, actor, note=body.note, now=utc_now_naive())
    await session.commit()
    return await _detail(session, event_id, actor)


@router.post("/approvals/{approval_id}/withdraw", response_model=EventDetail)
async def withdraw_event_approval(approval_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EventDetail:
    event_id = await _approval_event(session, approval_id)
    await approvals.withdraw(session, approval_id, actor)
    await session.commit()
    return await _detail(session, event_id, actor)


@router.get("/{event_id}/documents", response_model=list[DocumentView])
async def list_event_documents(event_id: uuid.UUID, session: DbSession, _actor: CurrentActor, archived: bool = False) -> list[DocumentView]:
    await _event(session, event_id)
    return [detail.document_view(d) for d in await documents.listing(session, event_id, archived)]


@router.post("/{event_id}/documents", response_model=DocumentView, status_code=status.HTTP_201_CREATED)
async def link_event_document(event_id: uuid.UUID, body: DocumentLink, session: DbSession, actor: CurrentActor) -> DocumentView:
    """Attach a file by its Drive link. The CRM keeps the link, not the file."""
    _may_edit(actor)
    event = await _event(session, event_id)
    row = await documents.link(session, event_id, kind=body.kind, filename=body.filename, url=body.url, drive_file_id=body.drive_file_id, content_type=body.content_type, user_id=actor.user_id, by_name=actor.name, now=utc_now_naive(), workspace=event.workspace)
    await session.commit()
    return detail.document_view(row)


@router.post("/{event_id}/documents/{document_id}/archive", status_code=status.HTTP_204_NO_CONTENT)
async def archive_event_document(event_id: uuid.UUID, document_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    await documents.archive(session, event_id, document_id, utc_now_naive())
    await session.commit()


@router.post("/{event_id}/documents/{document_id}/restore", status_code=status.HTTP_204_NO_CONTENT)
async def restore_event_document(event_id: uuid.UUID, document_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    await documents.archive(session, event_id, document_id, utc_now_naive(), restore=True)
    await session.commit()


async def _checklist(session: DbSession, event_id: uuid.UUID) -> list[ChecklistItemView]:
    return await detail.checklist_views(session, await _event(session, event_id), utc_now_naive().date())


@router.get("/{event_id}/checklist", response_model=list[ChecklistItemView])
async def list_event_checklist(event_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[ChecklistItemView]:
    await _event(session, event_id)
    return await _checklist(session, event_id)


@router.post("/{event_id}/checklist/generate", response_model=list[ChecklistItemView])
async def generate_event_checklist(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[ChecklistItemView]:
    """Add the template's items this event doesn't have yet. Running it again adds nothing."""
    _may_edit(actor)
    await checklist.generate(session, await _event(session, event_id), utc_now_naive())
    await session.commit()
    return await _checklist(session, event_id)


@router.post("/{event_id}/checklist/tailor", response_model=ChecklistTailorStarted, status_code=status.HTTP_202_ACCEPTED)
async def tailor_event_checklist(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ChecklistTailorStarted:
    """Ask the checklist agent for extra items. 409 while its slot is off. It only suggests: nothing is added, changed or closed until a person adds an item."""
    _may_edit(actor)
    run = await checklist_run.queue(session, await _event(session, event_id), utc_now_naive(), started_by=actor.user_id)
    await session.commit()
    return ChecklistTailorStarted(run_id=run.id)


@router.get("/{event_id}/checklist/suggestions", response_model=ChecklistSuggestions)
async def event_checklist_suggestions(event_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> ChecklistSuggestions:
    """What the checklist agent last suggested that the checklist does not hold yet. Reading adds nothing."""
    await _event(session, event_id)
    run_status, found, error = await checklist_run.suggestions(session, event_id)
    return ChecklistSuggestions(status=run_status, items=[ChecklistSuggestion(**s) for s in found], error=error)


@router.post("/{event_id}/checklist", response_model=list[ChecklistItemView], status_code=status.HTTP_201_CREATED)
async def add_event_checklist_item(event_id: uuid.UUID, body: ChecklistItemNew, session: DbSession, actor: CurrentActor) -> list[ChecklistItemView]:
    _may_edit(actor)
    await checklist.add(session, await _event(session, event_id), stage=body.stage, label=body.label, group=body.group, required=body.required, owner_kind=body.owner_kind, owner_id=body.owner_id, due_date=body.due_date, now=utc_now_naive())
    await session.commit()
    return await _checklist(session, event_id)


@router.patch("/{event_id}/checklist/{item_id}", response_model=list[ChecklistItemView])
async def change_event_checklist_item(event_id: uuid.UUID, item_id: uuid.UUID, body: ChecklistItemChange, session: DbSession, actor: CurrentActor) -> list[ChecklistItemView]:
    _may_edit(actor)
    await checklist.change(session, await _event(session, event_id), item_id, body.model_dump(exclude_unset=True, exclude={"comment"}), utc_now_naive(), actor_id=actor.user_id, comment=body.comment)
    await session.commit()
    return await _checklist(session, event_id)


@router.post("/{event_id}/checklist/{item_id}/comments", response_model=list[ChecklistItemView], status_code=status.HTTP_201_CREATED)
async def comment_on_event_checklist_item(event_id: uuid.UUID, item_id: uuid.UUID, body: ItemComment, session: DbSession, actor: CurrentActor) -> list[ChecklistItemView]:
    """Anyone who can work on events can comment; it's kept on the item with who and when."""
    _may_edit(actor)
    await checklist.comment(session, await _event(session, event_id), item_id, body.text, actor.user_id, utc_now_naive())
    await session.commit()
    return await _checklist(session, event_id)


@router.get("/{event_id}/payables", response_model=list[PayableView])
async def list_event_payables(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[PayableView]:
    """Provision only: nothing creates, sends or pays a payable yet."""
    if not (actor.can("manage_events") or actor.can("manage_sourcing")):
        raise Forbidden("Payables aren't part of your role.")
    await _event(session, event_id)
    return await detail.payables(session, event_id)
