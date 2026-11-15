"""Where My day's items come from: your prospects' follow-ups, today's meetings, new marketing
leads waiting for a first touch, replies you haven't answered, and decisions waiting on you."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, String, Text, and_, cast, column, false, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.dealcycle.vocabulary import MISSING, WAITING
from gtm.modules.meetings.work import hidden_ids, hold_ids, to_link_ids
from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.inbox.schemas import InboxItem
from gtm.modules.myday.ownership import Scope
from gtm.modules.myday.schemas import Callable, FollowUp, Meeting, NewLead, Ref, Reply, Suggestion
from gtm.modules.plan.schemas import FirstMeeting
from gtm.modules.outreach.vocabulary import REPLY_CATEGORIES, REPLY_KEY
from gtm.modules.prospects import followups as followups_done
from gtm.modules.prospects import zone_trust
from gtm.platform.clock import LocalDay
from gtm.platform.types import utc_now_naive
from gtm.modules.accounts.partner_only import partner_owned
from gtm.modules.mailboxes import privacy
from gtm.platform import workspace

contacts = table(
    "contacts",
    column("id", UUID), column("first_name", String), column("last_name", String), column("title", String),
    column("company_id", UUID), column("phone", String), column("email", String), column("linkedin_url", String),
    column("timezone", String), column("account_status", String), column("sequence_status", String),
    column("linkedin_status", String), column("call_disposition", String), column("call_notes", Text),
    column("next_followup_at"), column("sdr_id", UUID), column("assigned_to_id", UUID), column("do_not_contact", Boolean),
    column("timezone_source", String), column("enrichment_data", JSONB),
)  # fmt: skip
companies = table(
    "companies", column("id", UUID), column("name", String), column("account_status", String), column("marketing_channel", String),
)  # fmt: skip
_deals = workspace.table(
    "deals",
    column("id", UUID), column("name", String), column("assigned_to_id", UUID), column("sdr_id", UUID), column("deleted_at"),
    column("company_id", UUID), column("stage", String), column("pipeline_type", String),
)  # fmt: skip
_draft_rows = table("outreach_draft", column("id", UUID), column("workspace", String))
_enrollment_rows = table("enrollments", column("contact_id", UUID), column("workspace", String), column("enrolled_at"))
_deal_contacts = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))
_meetings = table(
    "meetings",
    column("id", UUID), column("title", String), column("company_id", UUID), column("deal_id", UUID), column("scheduled_at"),
    column("status", String), column("meeting_type", String), column("call_level", String), column("meeting_url", Text),
    column("owner_user_id", UUID), column("is_internal", Boolean), column("external_source", String), column("workspace", String),
    column("synced_by_user_id", UUID), column("attendees", JSONB),
)  # fmt: skip
_deal_state = table("deal_cycle_state", column("deal_id", UUID), column("brief", Text))
_activities = table(
    "activities",
    column("id", UUID), column("contact_id", UUID), column("deal_id", UUID), column("type", String), column("source", String),
    column("content", Text), column("email_subject", String), column("email_from", String), column("email_message_id", String), column("created_by_id", UUID),
    column("created_at"), column("metadata", JSONB), column("medium", String), column("email_to", Text), column("email_cc", Text), column("email_bcc", Text),
)  # fmt: skip
_assignments = table(
    "marketing_assignment_reminders",
    column("id", UUID), column("company_id", UUID), column("user_id", UUID), column("assigned_at"), column("remind_at"), column("status", String),
)  # fmt: skip
_tasks = table("tasks", column("system_key", String), column("status", String))
_cycle_meetings = table("deal_cycle_meetings", column("deal_id", UUID), column("scheduled_at"), column("notes_state", String))
_notifications = table(
    "notifications",
    column("id", UUID), column("user_id", UUID), column("type", String), column("title", String), column("body", Text),
    column("action_payload", JSONB), column("dismissed_at"), column("accepted_at"), column("created_at"), column("workspace", String),
)  # fmt: skip

# A follow-up on someone who's said no, booked or bounced isn't work.
DONE_SEQUENCE_STATUSES = ("not_interested", "meeting_booked", "bounced", "unsubscribed", "do_not_contact")
SUGGESTION_TYPES = ("meeting_booked_suggest_deal",)
# Outcomes that take a meeting off today's list.
NOT_HAPPENING = ("cancelled", "no_show", "rescheduled")
LEAD_WINDOW = timedelta(days=7)
REPLY_WINDOW = timedelta(days=3)
SUGGESTION_WINDOW = timedelta(days=14)
LIST_CAP = 100
# A meeting counts as over an hour after it starts. Its outcome is asked for until the rep answers, back to six weeks: nothing
# changes without that answer, and an old one is no longer a first meeting the plan could count.
ENDED = timedelta(hours=1)
CLOSE_WINDOW = timedelta(days=42)
CLOSE_CAP = 50
LINK_AHEAD = timedelta(days=7)
LINK_BEHIND = timedelta(days=14)


def owned_by(me: uuid.UUID):
    """Your prospects: you're their SDR, or their AE with no SDR on them. In Partnerships, the people at the partner accounts
    you're the partner AE or SDR on (46.4)."""
    if workspace.current() == workspace.PARTNER:
        return partner_owned(contacts.c.company_id, [me])
    if workspace.current() != workspace.SALES:
        return false()  # Marketing owns programs, not contacts (D5)
    return func.coalesce(contacts.c.sdr_id, contacts.c.assigned_to_id) == me


def workable():
    """Not on a parked (not a fit, DND) account, not finished with outreach, and not marked do not contact."""
    parked = select(companies.c.id).where(companies.c.account_status.in_(INACTIVE_STATUSES))
    return (
        or_(contacts.c.company_id.is_(None), contacts.c.company_id.not_in(parked)),
        func.coalesce(contacts.c.sequence_status, "").not_in(DONE_SEQUENCE_STATUSES),
        contacts.c.do_not_contact.is_not(True),
    )


async def callables(session: AsyncSession, rows: list[Any]) -> dict[uuid.UUID, Callable]:
    account_ids = list({row.company_id for row in rows if row.company_id})
    names = dict((await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(account_ids)))).all()) if account_ids else {}
    return {
        row.id: Callable(
            id=row.id, name=" ".join(p for p in (row.first_name, row.last_name) if p) or "Unnamed prospect", title=row.title,
            account=Ref(id=row.company_id, name=names[row.company_id]) if row.company_id in names else None,
            phone=row.phone, email=row.email, linkedin_url=row.linkedin_url, timezone=row.timezone, timezone_source=zone_trust.source_of(row), status=row.account_status,
            sequence_status=row.sequence_status, linkedin_status=row.linkedin_status, last_disposition=row.call_disposition,
        )  # fmt: skip
        for row in rows
    }


def _open_followups():
    """Follow-ups still to do: one that an email, a LinkedIn or WhatsApp message or a meeting has since met is done."""
    return ~followups_done.handled(contacts, utc_now_naive())


async def followups(session: AsyncSession, scope: Scope, day: LocalDay, since: datetime) -> list[FollowUp]:
    """Follow-ups due by the end of today, back to ``since`` (older ones are catch-up)."""
    rows = (
        await session.execute(
            select(contacts)
            .where(scope.followups(contacts), contacts.c.next_followup_at >= since, contacts.c.next_followup_at < day.end, *workable(), _open_followups())
            .order_by(contacts.c.next_followup_at)
            .limit(LIST_CAP)
        )
    ).all()
    people = await callables(session, rows)
    return [FollowUp(prospect=people[row.id], due_at=row.next_followup_at, note=row.call_notes) for row in rows]


async def followups_before(session: AsyncSession, scope: Scope, since: datetime) -> tuple[int, datetime | None]:
    """How many follow-ups have been overdue since before ``since``, and the oldest."""
    stmt = select(func.count(), func.min(contacts.c.next_followup_at)).where(
        scope.followups(contacts), contacts.c.next_followup_at < since, *workable(), _open_followups()
    )
    count, oldest = (await session.execute(stmt)).one()
    return int(count or 0), oldest


async def followups_between(session: AsyncSession, scope: Scope, start: datetime, end: datetime) -> int:
    window = (contacts.c.next_followup_at >= start) & (contacts.c.next_followup_at < end)
    return await session.scalar(select(func.count()).select_from(contacts).where(scope.followups(contacts), window, *workable(), _open_followups())) or 0


def my_deal_ids(me: uuid.UUID):
    return select(_deals.c.id).where(_deals.c.deleted_at.is_(None), or_(_deals.c.assigned_to_id == me, _deals.c.sdr_id == me))


def _meeting_rows(*where, work_only: bool = True):
    m = _meetings
    return (
        select(m, companies.c.name.label("account_name"), _deals.c.name.label("deal_name"), _deal_state.c.brief.label("deal_brief"))
        .outerjoin(companies, companies.c.id == m.c.company_id)
        .outerjoin(_deals, _deals.c.id == m.c.deal_id)
        .outerjoin(_deal_state, _deal_state.c.deal_id == m.c.deal_id)
        .where(m.c.is_internal.is_not(True), workspace.mine(m.c.workspace), *((m.c.id.not_in(hidden_ids()),) if work_only else ()), *where)
    )


def _to_meeting(r: Any) -> Meeting:
    return Meeting(
        id=r.id, title=r.title or "Meeting", at=r.scheduled_at, status=r.status, meeting_type=r.meeting_type, call_level=r.call_level,
        account=Ref(id=r.company_id, name=r.account_name) if r.company_id and r.account_name else None,
        deal=Ref(id=r.deal_id, name=r.deal_name) if r.deal_id and r.deal_name else None,
        # tl;dv keeps its recording page in meeting_url, not a link to join.
        url=None if r.external_source == "tldv" else r.meeting_url, has_brief=bool(r.deal_name and (r.deal_brief or "").strip()),
    )  # fmt: skip


def _mine(me: uuid.UUID):
    return or_(_meetings.c.owner_user_id == me, _meetings.c.deal_id.in_(my_deal_ids(me)))


async def _in_it(session: AsyncSession, me: uuid.UUID):
    """Only meetings you're in, though they're on your deal (gtm.modules.mailboxes.privacy)."""
    return privacy.meetings_seen(_meetings, await privacy.viewer(session, me))


async def meetings(session: AsyncSession, me: uuid.UUID, day: LocalDay) -> list[Meeting]:
    m = _meetings
    query = _meeting_rows(m.c.scheduled_at >= day.start, m.c.scheduled_at < day.end, func.coalesce(m.c.status, "").not_in(NOT_HAPPENING), _mine(me), await _in_it(session, me))
    return [_to_meeting(r) for r in (await session.execute(query.order_by(m.c.scheduled_at))).all()]


async def to_close(session: AsyncSession, me: uuid.UUID, day: LocalDay) -> list[Meeting]:
    """Your meetings from the last six weeks that ended with nothing logged: say what happened (held, no-show or moved). It stays until you do."""
    m = _meetings
    window = (m.c.scheduled_at >= day.now - CLOSE_WINDOW, m.c.scheduled_at < day.now - ENDED)
    query = _meeting_rows(*window, func.coalesce(m.c.status, "scheduled") == "scheduled", _mine(me), m.c.id.not_in(hold_ids()), await _in_it(session, me))
    return [_to_meeting(r) for r in (await session.execute(query.order_by(m.c.scheduled_at.desc()).limit(CLOSE_CAP))).all()]


async def to_link(session: AsyncSession, me: uuid.UUID, day: LocalDay) -> list[Meeting]:
    """On your calendar, this week or from the last two, with no account, and its title sounds like a sale: link it, rather than saying what happened."""
    m = _meetings
    window = (m.c.scheduled_at >= day.now - LINK_BEHIND, m.c.scheduled_at < day.now + LINK_AHEAD)
    query = _meeting_rows(*window, func.coalesce(m.c.status, "scheduled") == "scheduled", _mine(me), m.c.id.in_(to_link_ids()), m.c.id.not_in(hold_ids()), await _in_it(session, me), work_only=False)
    return [_to_meeting(r) for r in (await session.execute(query.order_by(m.c.scheduled_at).limit(10))).all()]


async def new_leads(session: AsyncSession, me: uuid.UUID, day: LocalDay) -> list[NewLead]:
    """Marketing accounts handed to you this week where you haven't touched anyone yet. Marketing hands accounts to Sales."""
    if workspace.current() != workspace.SALES:
        return []  # Partnerships has none, and Marketing only counts them (myday/pickup.py)
    a = _assignments
    rows = (
        await session.execute(
            select(a, companies.c.name, companies.c.marketing_channel)
            .join(companies, companies.c.id == a.c.company_id)
            .where(a.c.user_id == me, a.c.status.in_(("pending", "sent")), a.c.assigned_at >= day.now - LEAD_WINDOW)
            .order_by(a.c.assigned_at)
        )
    ).all()
    leads = []
    seen: set[uuid.UUID] = set()
    for row in rows:
        # Someone who's both the AE and the SDR on a lead has a reminder for each, and it's still one lead to pick up.
        if row.company_id in seen:
            continue
        seen.add(row.company_id)
        touched = await session.scalar(
            select(func.count()).select_from(_activities).where(
                _activities.c.created_by_id == me, _activities.c.created_at >= row.assigned_at,
                _activities.c.contact_id.in_(select(contacts.c.id).where(contacts.c.company_id == row.company_id)),
            )  # fmt: skip
        )
        if touched:
            continue
        people = (
            await session.execute(
                select(contacts).where(contacts.c.company_id == row.company_id, contacts.c.do_not_contact.is_not(True)).order_by(contacts.c.phone.is_(None), contacts.c.last_name).limit(3)
            )
        ).all()
        by_id = await callables(session, people)
        leads.append(NewLead(
            account=Ref(id=row.company_id, name=row.name), channel=row.marketing_channel, assigned_at=row.assigned_at,
            due_at=row.remind_at or row.assigned_at + timedelta(hours=24), prospects=[by_id[p.id] for p in people],
        ))  # fmt: skip
    return leads


async def replies(session: AsyncSession, me: uuid.UUID, day: LocalDay) -> list[Reply]:
    """Replies to your prospects in the last three days with nothing from you since, and no decision made on a campaign's.

    Campaign replies from before ``event_type`` was written say ``event``. One held for the Reply Agent shows from when it
    arrives, and its decision is on Review & send once the agent has read it.
    """
    act = _activities
    event = func.coalesce(act.c.metadata["event_type"].astext, act.c.metadata["event"].astext)
    # A reply belongs to the workspace of the campaign it answers: its draft's, else the person's latest campaign. One to a Sales campaign on a shared
    # company isn't on Partnerships' My day, nor the reverse (A7, 14 Nov). A reply to no campaign at all stays with the account's owners as before.
    sent = select(_draft_rows.c.workspace).where(cast(_draft_rows.c.id, String) == act.c.metadata["draft_id"].astext).scalar_subquery()
    latest = select(_enrollment_rows.c.workspace).where(_enrollment_rows.c.contact_id == contacts.c.id).order_by(_enrollment_rows.c.enrolled_at.desc()).limit(1).scalar_subquery()
    campaign = func.coalesce(sent, latest)
    rows = (
        await session.execute(
            select(contacts, act.c.id.label("activity_id"), act.c.email_subject, act.c.email_message_id, act.c.content, act.c.created_at.label("replied_at"), act.c.metadata.label("said"))
            .join(contacts, contacts.c.id == act.c.contact_id)
            # Only replies on email you're on (gtm.modules.mailboxes.privacy).
            .where(owned_by(me), act.c.created_at >= day.now - REPLY_WINDOW, event == "reply_received", contacts.c.do_not_contact.is_not(True), or_(campaign.is_(None), campaign == workspace.current()),
                   privacy.emails_seen(act, await privacy.viewer(session, me)))
            .order_by(act.c.created_at.desc())
            .limit(40)
        )
    ).all()
    newest: dict[uuid.UUID, Any] = {}
    for row in rows:
        newest.setdefault(row.id, row)
    waiting = []
    for row in newest.values():
        if (row.said or {}).get("reply_decision"):
            continue
        answered = await session.scalar(
            select(func.count()).select_from(act).where(act.c.contact_id == row.id, act.c.created_by_id == me, act.c.created_at > row.replied_at)
        )
        if not answered:
            waiting.append(row)
    people = await callables(session, waiting)
    keys = [f"{REPLY_KEY}{row.activity_id}" for row in waiting]
    deciding = set((await session.scalars(select(_tasks.c.system_key).where(_tasks.c.system_key.in_(keys), _tasks.c.status == "open"))).all()) if keys else set()
    return [
        Reply(activity_id=r.activity_id, prospect=people[r.id], subject=r.email_subject, snippet=(r.content or "")[:240] or None, at=r.replied_at,
              category=REPLY_CATEGORIES.get((r.said or {}).get("reply_category")), summary=(r.said or {}).get("reply_summary"), on_review_send=f"{REPLY_KEY}{r.activity_id}" in deciding,
              message_id=r.email_message_id, thread_id=(r.said or {}).get("gmail_thread_id") if (r.said or {}).get("synced_by_user_id") == str(me) else None)  # fmt: skip
        for r in waiting
    ]


async def _has_open_deal(session: AsyncSession, prospect_id: uuid.UUID | None, closed: Any) -> bool:
    """As accepting will find it: an open sales deal on their account, or one they're on. The calendar may have made it since."""
    if prospect_id is None:
        return False
    account = select(contacts.c.company_id).where(contacts.c.id == prospect_id).scalar_subquery()
    theirs = select(_deal_contacts.c.deal_id).where(_deal_contacts.c.contact_id == prospect_id)
    found = await session.scalar(
        select(_deals.c.id)
        .where(_deals.c.deleted_at.is_(None), _deals.c.pipeline_type == "deal", _deals.c.stage.not_in(closed), or_(_deals.c.company_id == account, _deals.c.id.in_(theirs)))
        .limit(1)
    )
    return found is not None


async def suggestions(session: AsyncSession, me: uuid.UUID, day: LocalDay) -> list[Suggestion]:
    n = _notifications
    rows = (
        await session.execute(
            select(n)
            .where(n.c.user_id == me, workspace.mine(n.c.workspace), n.c.type.in_(SUGGESTION_TYPES), n.c.dismissed_at.is_(None), n.c.accepted_at.is_(None),
                   n.c.created_at >= day.now - SUGGESTION_WINDOW)  # fmt: skip
            .order_by(n.c.created_at.desc())
            .limit(20)
        )
    ).all()
    closed = list((await pipeline_settings.load(session)).closed_ids) if rows else []
    out = []
    for row in rows:
        payload = row.action_payload if isinstance(row.action_payload, dict) else {}
        try:
            prospect_id = uuid.UUID(str(payload.get("contact_id"))) if payload.get("contact_id") else None
        except ValueError:
            prospect_id = None
        out.append(Suggestion(notification_id=row.id, type=row.type, title=row.title, body=row.body, prospect_id=prospect_id, at=row.created_at,
                              has_open_deal=await _has_open_deal(session, prospect_id, closed)))  # fmt: skip
    return out


async def without_doubles(
    session: AsyncSession, items: list[InboxItem], *, replies: list[Reply], new_leads: list[NewLead], first_meetings: list[FirstMeeting], now: datetime,
) -> list[InboxItem]:  # fmt: skip
    """Takes out an alert about what a panel on this page already lists. One about a teammate's lead or meeting stays, as no panel shows it."""
    leads = {lead.account.id for lead in new_leads}
    shown: dict[str, set[uuid.UUID]] = {
        "reply_received": {reply.prospect.id for reply in replies},
        "marketing_assignment_untouched": leads,
        "lead_pickup_overdue": leads,
        "first_meeting_unmarked": {meeting.meeting_id for meeting in first_meetings},
    }
    deals = {item.record.id for item in items if item.record and item.kind in ("deal_notes_missing", "deal_brief_ready")}
    if deals:
        m = _cycle_meetings
        found = (await session.execute(select(m.c.deal_id, m.c.notes_state).where(m.c.deal_id.in_(deals), or_(m.c.notes_state == MISSING, and_(m.c.notes_state == WAITING, m.c.scheduled_at > now))))).all()
        shown["deal_notes_missing"] = {row.deal_id for row in found if row.notes_state == MISSING}
        shown["deal_brief_ready"] = {row.deal_id for row in found if row.notes_state == WAITING}
    return [item for item in items if not (item.record and item.record.id in shown.get(item.kind, ()))]
