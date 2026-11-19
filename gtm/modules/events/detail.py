"""What the event page reads: one event with its stage, history, approvals, documents and checklist."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import approvals, checklist, documents, fireside, readiness, service, stages
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventChecklistItemHistoryRecord, EventApprovalRecord, EventChecklistItemRecord, EventDocumentRecord, EventPayableRecord, EventRecord, EventStatusHistoryRecord
from gtm.modules.events.schemas import ApprovalView, ChecklistItemView, EventProgress, ItemHistoryView, DecisionView, DocumentView, EventDetail, EventTab, PayableView, EventStatusChange
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

# Tabs a later phase fills in. They are registered here so the page has its slots now; ``ready`` flips when that phase lands.
TABS: list[EventTab] = [EventTab(key="accounts", label="Accounts", ready=True), EventTab(key="logistics", label="Logistics", ready=True), EventTab(key="leads", label="Leads", ready=True), EventTab(key="results", label="Results", ready=True)]


async def names_of(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(wanted)))).tuples().all()) if wanted else {}


def _person(names: dict[uuid.UUID, str], user_id: uuid.UUID | None) -> PersonRef | None:
    return PersonRef(id=user_id, name=names.get(user_id, "Someone")) if user_id else None


def checklist_view(item: EventChecklistItemRecord, names: dict[uuid.UUID, str], today: date, current: str = "Proposed", history: list[EventChecklistItemHistoryRecord] | None = None) -> ChecklistItemView:
    closed = item.status in v.CLOSED_ITEM
    late = bool(item.due_date and item.due_date < today and not closed)
    ahead = item.stage in v.STATUSES and v.rank(item.stage) > v.rank(current)
    return ChecklistItemView(
        id=item.id, stage=item.stage, group=item.group, label=item.label, status=item.status, required=item.required, owner=_person(names, item.owner_id), due_date=item.due_date,
        organiser_deadline=item.organiser_deadline, overdue=late, template_key=item.template_key, owner_kind=item.owner_kind, owner_function=item.owner_function,  # type: ignore[arg-type]
        bucket="done" if closed else "overdue" if late else "not_ready" if ahead else "due", done_by=_person(names, item.done_by_id), done_at=item.done_at,
        history=[ItemHistoryView(id=h.id, kind=h.kind, from_value=_label(h, names, h.from_value), to_value=_label(h, names, h.to_value), comment=h.comment, actor=_person(names, h.actor_id), source=h.source, at=h.at) for h in history or []],
    )  # fmt: skip


def _label(entry: EventChecklistItemHistoryRecord, names: dict[uuid.UUID, str], value: str | None) -> str | None:
    """A reassignment's from/to are user ids; show the names."""
    if entry.kind == "reassigned" and value:
        try:
            return names.get(uuid.UUID(value), "Someone")
        except ValueError:
            return value
    return value


async def checklist_views(session: AsyncSession, event: EventRecord, today: date) -> list[ChecklistItemView]:
    items = await checklist.items(session, event.id)
    histories = list((await session.scalars(select(EventChecklistItemHistoryRecord).where(EventChecklistItemHistoryRecord.event_id == event.id).order_by(EventChecklistItemHistoryRecord.at))).all())
    ids: set[uuid.UUID | None] = {i.owner_id for i in items} | {i.done_by_id for i in items} | {h.actor_id for h in histories}
    for h in histories:
        if h.kind == "reassigned":
            ids |= {uuid.UUID(x) for x in (h.from_value, h.to_value) if x}
    names = await names_of(session, ids)
    return [checklist_view(i, names, today, event.status or v.STATUSES[0], [h for h in histories if h.item_id == i.id]) for i in items]


async def approval_views(session: AsyncSession, rows: list[EventApprovalRecord], actor: Actor) -> list[ApprovalView]:
    if not rows:
        return []
    by_approval = await approvals.live_decisions(session, [r.id for r in rows])  # answers set aside by an amount/currency reset are history only
    decisions = [d for ds in by_approval.values() for d in ds]
    ceo_only = await approvals.fit_check_on(session)
    waiting = {r.id: await approvals.current_approvers(session, r, by_approval.get(r.id, [])) for r in rows}
    names = await names_of(session, {r.requested_by_id for r in rows} | {d.decided_by_id for d in decisions} | {u for ids in waiting.values() for u in ids})
    out = []
    for row in rows:
        out.append(ApprovalView(
            id=row.id, event_id=row.event_id, kind=row.kind, status=row.status, step=row.step, steps=max(1, len(row.chain or [])), mode=row.mode or "sequence", waiting_on=[_person(names, u) for u in waiting[row.id] if u],  # type: ignore[misc]
            amount_cents=row.amount_cents, currency=row.currency, description=row.description, note=row.note, vendor=row.vendor, outcome=row.outcome, requested_by=_person(names, row.requested_by_id),
            created_at=row.created_at, decided_at=row.decided_at, can_decide=approvals.may_decide(row, actor, by_approval.get(row.id, []), ceo_only=ceo_only),
            decisions=[DecisionView(step=d.step, decision=d.decision, reason=d.reason, decided_by=_person(names, d.decided_by_id), decided_at=d.decided_at) for d in decisions if d.approval_id == row.id],
        ))  # fmt: skip
    return out


def document_view(row: EventDocumentRecord) -> DocumentView:
    return DocumentView(id=row.id, kind=row.kind, filename=row.filename, url=row.drive_web_view_link, uploaded_by_name=row.uploaded_by_name, created_at=row.created_at, archived=row.archived_at is not None)


async def payables(session: AsyncSession, event_id: uuid.UUID) -> list[PayableView]:
    rows = (await session.scalars(select(EventPayableRecord).where(EventPayableRecord.event_id == event_id).order_by(EventPayableRecord.created_at))).all()
    return [PayableView(id=r.id, amount_cents=r.amount_cents, currency=r.currency, due_date=r.due_date, agreement_doc_id=r.agreement_doc_id, external_ref=r.external_ref, status=r.status, sent_at=r.sent_at, paid_at=r.paid_at, confirmation_ref=r.confirmation_ref) for r in rows]


async def build(session: AsyncSession, event_id: uuid.UUID, actor: Actor, today: date) -> EventDetail:
    record = await session.get(EventRecord, event_id)
    if record is None:
        raise NotFound("That event doesn't exist.")
    row = next(item for item in await service.list_events(session) if item.id == event_id)
    history = list((await session.scalars(select(EventStatusHistoryRecord).where(EventStatusHistoryRecord.event_id == event_id).order_by(EventStatusHistoryRecord.changed_at))).all())
    approval_rows = list((await session.scalars(select(EventApprovalRecord).where(EventApprovalRecord.event_id == event_id).order_by(EventApprovalRecord.created_at))).all())
    items = await checklist.items(session, event_id)
    names = await names_of(session, {h.changed_by_id for h in history})
    done = checklist.progress(items)
    current = record.status or v.STATUSES[0]
    following = v.STATUSES[v.rank(current) + 1] if current != v.STATUSES[-1] else None
    return EventDetail(
        event=row, can_edit=actor.can("manage_events") or actor.can("manage_sourcing"), stages=list(v.STATUSES), stage_labels=v.stage_labels(record.type), next_status=following,
        confirm_blockers=await stages.confirmed_gate(session, record) if current != v.CONFIRMED and current != v.STATUSES[-1] else [],
        history=[EventStatusChange(id=h.id, from_status=h.from_status, to_status=h.to_status, changed_by=_person(names, h.changed_by_id), changed_at=h.changed_at, reason=h.reason) for h in history],
        approvals=await approval_views(session, approval_rows, actor), documents=[document_view(d) for d in await documents.listing(session, event_id)],
        checklist=await checklist_views(session, record, today), tabs=[*TABS, EventTab(key=fireside.TAB, label="Fireside", ready=True)] if fireside.has_tab(record, actor) else TABS, fit_summary=None, progress=EventProgress(**done), readiness=await readiness.view(session, event_id),
    )  # fmt: skip
