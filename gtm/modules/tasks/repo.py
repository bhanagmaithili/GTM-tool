"""Reads over ``tasks``: whose they are, what they're about, and the sequence step behind them."""
from __future__ import annotations

import uuid
from collections import Counter
from typing import Any

from sqlalchemy import Boolean, Date, Integer, Select, String, Text, and_, case, column, func, or_, select, table, true
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.prospects import zone_trust
from gtm.modules.accounts import gone
from gtm.modules.accounts.vocabulary import REVIEW_STATUS_ACTION
from gtm.modules.prospects.vocabulary import NEW_NUMBER_ACTION
from gtm.modules.watchtower.vocabulary import PARTNER_SIGNAL_ACTION
from gtm.modules.meetings.work import customer_only_accounts
from gtm.modules.outreach.vocabulary import TASK_SOURCE
from gtm.modules.tasks.schemas import TaskComment, TaskItem, TaskProspect, TaskRecord, TaskStep
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform import workspace

tasks = table(
    "tasks",
    column("id", UUID), column("entity_type", String), column("entity_id", UUID), column("task_type", String),
    column("title", String), column("description", Text), column("status", String), column("priority", String),
    column("source", String), column("recommended_action", String), column("due_at"), column("assigned_to_id", UUID),
    column("created_by_id", UUID), column("completed_at"), column("created_at"), column("updated_at"),
    column("enrollment_id", UUID), column("step_id", UUID), column("system_key", String), column("workspace", String), column("action_payload", JSONB),
    column("program", String), column("channel", String), column("approver_id", UUID), column("done_when", Text), column("recurrence", String),
    column("depends_on_id", UUID), column("approved_at"), column("approved_by_id", UUID), column("import_key"),
    column("source_kind", String), column("source_id", String),
)  # fmt: skip
_events = table("access_events", column("action", String), column("target_id", String), column("detail", JSONB))
comments = table("task_comments", column("id", UUID), column("task_id", UUID), column("body", Text), column("created_by_id", UUID), column("created_at"))
_contacts = table(
    "contacts",
    column("id", UUID), column("first_name", String), column("last_name", String), column("title", String),
    column("company_id", UUID), column("email", String), column("phone", String), column("linkedin_url", String),
    column("timezone", String), column("sequence_status", String), column("linkedin_status", String), column("do_not_contact", Boolean),
    column("timezone_source", String), column("enrichment_data", JSONB),
)  # fmt: skip
_deals = workspace.table("deals", column("id", UUID), column("name", String), column("company_id", UUID))
_companies = table("companies", column("id", UUID), column("name", String), column("domain", String))
_enrollments = table("enrollments", column("id", UUID), column("sequence_id", UUID))
_sequences = table("sequences", column("id", UUID), column("name", String))
_crm_events = table("events", column("id", UUID), column("name", String), column("date_start", Date))
_steps = table(
    "sequence_steps", column("id", UUID), column("sequence_id", UUID), column("version_id", UUID), column("order", Integer), column("type", String),
    column("send_via", String), column("linkedin_category", String), column("email_mode", String),
)  # fmt: skip

OPEN = "open"
DONE = ("completed", "dismissed")
PRIORITY_RANK = case((tasks.c.priority == "high", 0), (tasks.c.priority == "medium", 1), else_=2)
# What the agents and the migration leave for a person, which no other page lists: a commitment made on a deal, someone
# to follow up personally, an agency account to revisit, a new number to find. A campaign's own decisions stay on Review & send.
FOR_A_PERSON = ("missing_data", "deal_commitment", "follow_up_personally", "revisit_agency_account", "linkedin_not_sent", "overdue_followups", REVIEW_STATUS_ACTION, NEW_NUMBER_ACTION, PARTNER_SIGNAL_ACTION)
POST_SALE_KEY = "deal_closed_won"


def for_a_person():
    return and_(tasks.c.task_type == "system", tasks.c.source == TASK_SOURCE, tasks.c.recommended_action.in_(FOR_A_PERSON))


def _system_sales_task_on_a_customer():
    """Something the system raised to move a sale along, on an account that's won with nothing open. A won deal's own handoff is delivery, and a sequence step is one someone enrolled."""
    customers = customer_only_accounts()
    about_one = or_(
        and_(tasks.c.entity_type.in_(("company", "account")), tasks.c.entity_id.in_(customers)),
        and_(tasks.c.entity_type == "deal", tasks.c.entity_id.in_(select(_deals.c.id).where(_deals.c.company_id.in_(customers)))),
        and_(tasks.c.entity_type == "contact", tasks.c.entity_id.in_(select(_contacts.c.id).where(_contacts.c.company_id.in_(customers)))),
    )
    return and_(tasks.c.task_type == "system", tasks.c.enrollment_id.is_(None), func.coalesce(tasks.c.system_key, "").not_like(f"{POST_SALE_KEY}%"), about_one)


def listed(*, any_workspace: bool = False):
    """The tasks the lists show: with the old auto-generated tasks switched off, the ones people made and the ones left for a person. Never the system's push on a customer's sale that's over."""
    shown = true() if get_settings().enable_system_tasks else or_(tasks.c.task_type == "manual", for_a_person())
    # Each workspace lists its own (46.4), except where a record is shared by both (an event: its tasks take their owner's workspace, so Marketing's and Sales' both show on its page).
    return and_(shown, ~_system_sales_task_on_a_customer(), true() if any_workspace else workspace.mine(tasks.c.workspace))


def workable():
    """A sequence step on someone marked do not contact, or on a deleted or merged account, isn't work, even if their sequence hasn't ended.
    A campaign started past a do not contact by the account's AE or SDR (sequences/stops.py) carries on, and its steps are work."""
    dnc = select(_contacts.c.id).where(_contacts.c.do_not_contact.is_(True))
    gone_people = select(_contacts.c.id).where(_contacts.c.company_id.in_(gone.accounts()))
    past = select(_events.c.target_id).where(_events.c.action == "sequence_override", _events.c.detail["blockers"].contains(["do_not_contact"]))
    past_it = tasks.c.enrollment_id.is_not(None) & func.cast(tasks.c.enrollment_id, Text).in_(past)
    return or_(tasks.c.source.is_distinct_from("cadence"), tasks.c.entity_type != "contact", and_(tasks.c.entity_id.not_in(gone_people), or_(tasks.c.entity_id.not_in(dnc), past_it)))


def kind_of(row: Any) -> str:
    if row.enrollment_id or row.source == "cadence":
        return "sequence"
    if row.task_type != "system" or (row.source == TASK_SOURCE and row.recommended_action in FOR_A_PERSON):
        return "task"
    return "suggested"


def base_query() -> Select:
    assignee, creator, approver = aliased(UserRecord), aliased(UserRecord), aliased(UserRecord)
    return (
        select(tasks, assignee.name.label("assignee_name"), creator.name.label("creator_name"), approver.name.label("approver_name"))
        .outerjoin(assignee, assignee.id == tasks.c.assigned_to_id)
        .outerjoin(creator, creator.id == tasks.c.created_by_id)
        .outerjoin(approver, approver.id == tasks.c.approver_id)
    )


def open_order() -> tuple:
    """Overdue and soonest first; undated last; then the most important."""
    return (case((tasks.c.due_at.is_(None), 1), else_=0), tasks.c.due_at, PRIORITY_RANK, tasks.c.created_at)


def _name(first: str | None, last: str | None) -> str:
    return " ".join(part for part in (first, last) if part) or "Unnamed prospect"


async def _records(session: AsyncSession, rows: list[Any]) -> tuple[dict, dict]:
    """Every task's record, and the prospect itself for prospect tasks."""
    ids: dict[str, set[uuid.UUID]] = {"contact": set(), "deal": set(), "company": set(), "sequence": set(), "event": set()}
    for row in rows:
        if row.entity_type in ids:
            ids[row.entity_type].add(row.entity_id)
    records: dict[tuple[str, uuid.UUID], TaskRecord] = {}
    prospects: dict[uuid.UUID, TaskProspect] = {}
    account_names: dict[uuid.UUID, str] = {}
    contact_rows = (await session.execute(select(_contacts).where(_contacts.c.id.in_(list(ids["contact"]))))).all() if ids["contact"] else []
    deal_rows = (await session.execute(select(_deals).where(_deals.c.id.in_(list(ids["deal"]))))).all() if ids["deal"] else []
    account_ids = ids["company"] | {r.company_id for r in [*contact_rows, *deal_rows] if r.company_id}
    for row in (await session.execute(select(_companies).where(_companies.c.id.in_(list(account_ids))))).all() if account_ids else []:
        account_names[row.id] = row.name
        records[("company", row.id)] = TaskRecord(type="company", id=row.id, name=row.name, subtitle=row.domain)
    for row in (await session.execute(select(_sequences).where(_sequences.c.id.in_(list(ids["sequence"]))))).all() if ids["sequence"] else []:
        records[("sequence", row.id)] = TaskRecord(type="sequence", id=row.id, name=row.name, subtitle="Campaign")
    for row in (await session.execute(select(_crm_events.c.id, _crm_events.c.name, _crm_events.c.date_start).where(_crm_events.c.id.in_(list(ids["event"]))))).all() if ids["event"] else []:
        # An event task (the checklist's, or one made by hand) names the event and its first day; a deleted event leaves no record, and the row copes.
        records[("event", row.id)] = TaskRecord(type="event", id=row.id, name=row.name, subtitle=f"{row.date_start:%b} {row.date_start.day}, {row.date_start.year}" if row.date_start else None)
    for row in contact_rows:
        name = _name(row.first_name, row.last_name)
        subtitle = " · ".join(part for part in (row.title, account_names.get(row.company_id)) if part) or None
        records[("contact", row.id)] = TaskRecord(type="contact", id=row.id, name=name, subtitle=subtitle)
        prospects[row.id] = TaskProspect(
            id=row.id, name=name, email=row.email, phone=row.phone, linkedin_url=row.linkedin_url, timezone=row.timezone, timezone_source=zone_trust.source_of(row),
            sequence_status=row.sequence_status, linkedin_status=row.linkedin_status,
        )  # fmt: skip
    for row in deal_rows:
        records[("deal", row.id)] = TaskRecord(type="deal", id=row.id, name=row.name, subtitle=account_names.get(row.company_id))
    return records, prospects


async def _steps_for(session: AsyncSession, rows: list[Any]) -> dict[uuid.UUID, TaskStep]:
    step_ids = {row.step_id for row in rows if row.step_id}
    if not step_ids:
        return {}
    found = (
        await session.execute(
            select(_steps, _sequences.c.name.label("sequence_name"))
            .join(_sequences, _sequences.c.id == _steps.c.sequence_id)
            .where(_steps.c.id.in_(list(step_ids)))
        )
    ).all()
    # "Step 2 of 5" counts the steps of the version the person is on.
    totals = dict(
        (await session.execute(select(_steps.c.version_id, func.count()).where(_steps.c.version_id.in_(list({r.version_id for r in found if r.version_id})))
                               .group_by(_steps.c.version_id))).all()  # fmt: skip
    )
    return {
        row.id: TaskStep(
            sequence_id=row.sequence_id, sequence_name=row.sequence_name, number=row.order + 1, total=totals.get(row.version_id, 0),
            type=row.type, send_via=row.send_via, linkedin_category=row.linkedin_category, email_mode=row.email_mode,
        )  # fmt: skip
        for row in found
    }


def _reply_signal(row: Any) -> uuid.UUID | None:
    payload = row.action_payload if row.source == "marketing_signal" and isinstance(row.action_payload, dict) else {}
    return uuid.UUID(payload["signal_id"]) if payload.get("signal_id") else None


async def to_items(session: AsyncSession, actor: Actor, rows: list[Any]) -> list[TaskItem]:
    if not rows:
        return []
    records, prospects = await _records(session, rows)
    steps = await _steps_for(session, rows)
    counted = Counter(
        dict((await session.execute(select(comments.c.task_id, func.count()).where(comments.c.task_id.in_([r.id for r in rows])).group_by(comments.c.task_id))).all())
    )
    items = []
    for row in rows:
        kind = kind_of(row)
        manages = actor.is_admin or row.assigned_to_id == actor.user_id or (row.task_type == "manual" and row.created_by_id == actor.user_id)
        items.append(TaskItem(
            id=row.id, title=row.title, description=row.description, status=row.status, priority=row.priority, kind=kind,
            due_at=row.due_at, completed_at=row.completed_at, created_at=row.created_at, updated_at=row.updated_at or row.created_at,
            assignee=PersonRef(id=row.assigned_to_id, name=row.assignee_name) if row.assignee_name else None,
            created_by=PersonRef(id=row.created_by_id, name=row.creator_name) if row.creator_name else None,
            record=records.get((row.entity_type, row.entity_id)),
            program=row.program or ((row.action_payload or {}).get("program") if isinstance(row.action_payload, dict) else None),
            channel=row.channel,
            approver=PersonRef(id=row.approver_id, name=row.approver_name) if row.approver_id and row.approver_name else None,
            done_when=row.done_when,
            recurrence=row.recurrence,
            depends_on_id=row.depends_on_id,
            approved_at=row.approved_at,
            prospect=prospects.get(row.entity_id) if row.entity_type == "contact" else None,
            step=steps.get(row.step_id) if row.step_id else None,
            comment_count=counted.get(row.id, 0),
            reply_signal_id=_reply_signal(row),
            recommended_action=row.recommended_action if kind == "suggested" or row.recommended_action in FOR_A_PERSON else None,
            can_manage=manages and not actor.impersonated_by,
            can_delete=(actor.is_admin or row.created_by_id == actor.user_id) and not actor.impersonated_by,
        ))  # fmt: skip
    return items


async def task_comments(session: AsyncSession, task_id: uuid.UUID) -> list[TaskComment]:
    author = aliased(UserRecord)
    rows = (
        await session.execute(
            select(comments, author.name.label("author_name"))
            .outerjoin(author, author.id == comments.c.created_by_id)
            .where(comments.c.task_id == task_id)
            .order_by(comments.c.created_at)
        )
    ).all()
    return [
        TaskComment(id=r.id, body=r.body, author=PersonRef(id=r.created_by_id, name=r.author_name) if r.author_name else None, at=r.created_at)
        for r in rows
    ]


def search(q: str):
    """Title, description or the record's name."""
    like = f"%{q.strip()}%"
    contact_match = select(_contacts.c.id).where(func.concat_ws(" ", _contacts.c.first_name, _contacts.c.last_name).ilike(like))
    deal_match = select(_deals.c.id).where(_deals.c.name.ilike(like))
    account_match = select(_companies.c.id).where(_companies.c.name.ilike(like))
    return or_(
        tasks.c.title.ilike(like),
        tasks.c.description.ilike(like),
        (tasks.c.entity_type == "contact") & tasks.c.entity_id.in_(contact_match),
        (tasks.c.entity_type == "deal") & tasks.c.entity_id.in_(deal_match),
        (tasks.c.entity_type == "company") & tasks.c.entity_id.in_(account_match),
    )
