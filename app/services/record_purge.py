"""FK-safe hard deletes for prospects, deals and accounts.

Every wipe path (admin "Clear" resets, delete-all / bulk prospect deletes,
the account-sourcing reset, the ClickUp re-import's purge) goes through these
helpers, so the dependent cleanup lives in one place. They only stage
statements on the session; the caller commits ONCE, so a wipe either happens
completely or not at all.

Foreign keys that are NO ACTION and therefore must be cleared first (a bare
DELETE of the parent raises ForeignKeyViolation and the request 500s):

* contacts:    outreach_sequences, reminders, enrollments
* deals:       company_stage_milestones.deal_id, deal_documents
* companies:   outreach_sequences, reminders, company_stage_milestones
* activities:  company_stage_milestones.source_activity_id
* tasks:       task_comments

Everything else referencing these tables cascades or is SET NULL in the
schema (deal_contacts, angel_mappings, call_recordings, stage and status
history, meetings, custom demos, signals, recotap rows).

Activity history is handled deliberately: an activity that also belongs to a
deal is deal history and survives a prospect wipe (only its contact link is
cleared); likewise a call on a deleted deal that names a surviving contact
stays on that contact.
"""
from __future__ import annotations

from typing import Optional, Sequence
from uuid import UUID

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.angel import AngelMapping
from app.models.company import Company
from app.models.company_stage_milestone import CompanyStageMilestone
from app.models.contact import Contact
from app.models.deal import Deal, DealContact
from app.models.deal_document import DealDocument
from app.models.outreach import OutreachSequence, OutreachStep
from app.models.reminder import Reminder
from app.models.sequence import Enrollment
from app.models.task import Task, TaskComment


def _count(result) -> int:
    return int(result.rowcount or 0)


def _in(column, ids: Optional[Sequence[UUID]]):
    """``column IN ids``, or "any non-null value" when ids is None (wipe all)."""
    return column.in_(list(ids)) if ids is not None else column.is_not(None)


async def delete_activities(session: AsyncSession, condition) -> int:
    """Delete the activities matching ``condition``.

    A stage milestone may name one of them as its source; that NO ACTION link
    is cleared first (the milestone itself stays).
    """
    doomed = select(Activity.id).where(condition)
    await session.execute(
        update(CompanyStageMilestone)
        .where(CompanyStageMilestone.source_activity_id.in_(doomed))
        .values(source_activity_id=None)
        .execution_options(synchronize_session=False)
    )
    return _count(await session.execute(delete(Activity).where(condition)))


async def _delete_tasks(session: AsyncSession, condition) -> int:
    task_ids = select(Task.id).where(condition)
    await session.execute(delete(TaskComment).where(TaskComment.task_id.in_(task_ids)))
    return _count(await session.execute(delete(Task).where(condition)))


async def purge_contacts(
    session: AsyncSession,
    contact_ids: Optional[Sequence[UUID]],
    *,
    keep_activity_history: bool,
) -> dict[str, int]:
    """Hard-delete these contacts (every contact when ``contact_ids`` is None).

    ``keep_activity_history=True`` keeps every activity and only clears its
    contact link (single/bulk prospect delete). Otherwise the prospect's own
    activities go, but any that are also deal history are kept and detached.
    """
    stats: dict[str, int] = {}
    if contact_ids is not None and not contact_ids:
        return {"contacts_deleted": 0}

    if keep_activity_history:
        stats["activities_detached"] = _count(await session.execute(
            update(Activity)
            .where(_in(Activity.contact_id, contact_ids))
            .values(contact_id=None)
            .execution_options(synchronize_session=False)
        ))
        stats["activities_deleted"] = 0
    else:
        stats["activities_detached"] = _count(await session.execute(
            update(Activity)
            .where(_in(Activity.contact_id, contact_ids), Activity.deal_id.is_not(None))
            .values(contact_id=None)
            .execution_options(synchronize_session=False)
        ))
        stats["activities_deleted"] = await delete_activities(
            session, _in(Activity.contact_id, contact_ids)
        )

    sequence_ids = select(OutreachSequence.id).where(_in(OutreachSequence.contact_id, contact_ids))
    await session.execute(delete(OutreachStep).where(OutreachStep.sequence_id.in_(sequence_ids)))
    stats["outreach_sequences_deleted"] = _count(await session.execute(
        delete(OutreachSequence).where(_in(OutreachSequence.contact_id, contact_ids))
    ))
    stats["deal_contacts_deleted"] = _count(await session.execute(
        delete(DealContact).where(_in(DealContact.contact_id, contact_ids))
    ))
    stats["reminders_deleted"] = _count(await session.execute(
        delete(Reminder).where(_in(Reminder.contact_id, contact_ids))
    ))
    stats["angel_mappings_deleted"] = _count(await session.execute(
        delete(AngelMapping).where(_in(AngelMapping.contact_id, contact_ids))
    ))
    # tasks.entity_id is polymorphic (no FK), so contact deletion must clean
    # them explicitly or they orphan into ghost rows the Tasks workspace still
    # lists. Cadence tasks hang off the enrollment, whose entity may differ.
    contact_tasks = Task.entity_type == "contact"
    if contact_ids is not None:
        contact_tasks = and_(contact_tasks, Task.entity_id.in_(list(contact_ids)))
    enrollment_ids = select(Enrollment.id).where(_in(Enrollment.contact_id, contact_ids))
    stats["tasks_deleted"] = await _delete_tasks(
        session, or_(contact_tasks, Task.enrollment_id.in_(enrollment_ids))
    )
    # Cadence enrollments have a NO ACTION FK to contacts; the shared
    # sequence templates stay.
    stats["enrollments_deleted"] = _count(await session.execute(
        delete(Enrollment).where(_in(Enrollment.contact_id, contact_ids))
    ))
    contact_scope = Contact.id.in_(list(contact_ids)) if contact_ids is not None else Contact.id.is_not(None)
    stats["contacts_deleted"] = _count(await session.execute(delete(Contact).where(contact_scope)))
    return stats


async def purge_deals(session: AsyncSession, deal_ids: Optional[Sequence[UUID]]) -> dict[str, int]:
    """Hard-delete these deals (every deal when ``deal_ids`` is None).

    Activities on a deal that also name a contact are that contact's history:
    they stay, detached from the deal. The rest go with the deal.
    """
    stats: dict[str, int] = {}
    if deal_ids is not None and not deal_ids:
        return {"deals_deleted": 0}

    stats["deal_documents_deleted"] = _count(await session.execute(
        delete(DealDocument).where(_in(DealDocument.deal_id, deal_ids))
    ))
    stats["milestones_deleted"] = _count(await session.execute(
        delete(CompanyStageMilestone).where(_in(CompanyStageMilestone.deal_id, deal_ids))
    ))
    deal_tasks = Task.entity_type == "deal"
    if deal_ids is not None:
        deal_tasks = and_(deal_tasks, Task.entity_id.in_(list(deal_ids)))
    stats["tasks_deleted"] = await _delete_tasks(session, deal_tasks)
    stats["deal_contacts_deleted"] = _count(await session.execute(
        delete(DealContact).where(_in(DealContact.deal_id, deal_ids))
    ))
    stats["activities_detached"] = _count(await session.execute(
        update(Activity)
        .where(_in(Activity.deal_id, deal_ids), Activity.contact_id.is_not(None))
        .values(deal_id=None)
        .execution_options(synchronize_session=False)
    ))
    stats["activities_deleted"] = await delete_activities(session, _in(Activity.deal_id, deal_ids))
    deal_scope = Deal.id.in_(list(deal_ids)) if deal_ids is not None else Deal.id.is_not(None)
    stats["deals_deleted"] = _count(await session.execute(delete(Deal).where(deal_scope)))
    return stats


async def purge_company(session: AsyncSession, company_id: UUID) -> dict[str, int]:
    """Hard-delete one account with its deals and prospects."""
    deal_ids = list((await session.execute(select(Deal.id).where(Deal.company_id == company_id))).scalars().all())
    contact_ids = list(
        (await session.execute(select(Contact.id).where(Contact.company_id == company_id))).scalars().all()
    )
    stats: dict[str, int] = {}
    for key, value in (await purge_deals(session, deal_ids)).items():
        stats[key] = stats.get(key, 0) + value
    for key, value in (await purge_contacts(session, contact_ids, keep_activity_history=False)).items():
        stats[key] = stats.get(key, 0) + value

    sequence_ids = select(OutreachSequence.id).where(OutreachSequence.company_id == company_id)
    await session.execute(delete(OutreachStep).where(OutreachStep.sequence_id.in_(sequence_ids)))
    await session.execute(delete(OutreachSequence).where(OutreachSequence.company_id == company_id))
    await session.execute(delete(Reminder).where(Reminder.company_id == company_id))
    await session.execute(delete(CompanyStageMilestone).where(CompanyStageMilestone.company_id == company_id))
    await _delete_tasks(session, and_(Task.entity_type == "company", Task.entity_id == company_id))
    stats["companies_deleted"] = _count(await session.execute(delete(Company).where(Company.id == company_id)))
    return stats
