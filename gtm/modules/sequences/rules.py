"""Who may be enrolled, and when someone must leave a sequence. One set of rules, checked on enrolling and again
right before every send and every task, so nobody gets an email after they replied, booked or opted out.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts.customers import customers_among
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.deals import stages
from gtm.modules.migration.titles import director_or_above
from gtm.modules.prospect_runs import email_doubts
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT, outreach_settings
from gtm.platform.domains import is_personal_mail
from gtm.platform.identity import UserRecord

_deals = table("deals", column("id", UUID), column("name", String), column("company_id", UUID), column("stage", String),
               column("assigned_to_id", UUID), column("created_at"), column("deleted_at"))  # fmt: skip
_deal_contacts = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))
_meetings = table("meetings", column("id", UUID), column("company_id", UUID), column("created_at"), column("status", String),
                  column("is_internal", Boolean))  # fmt: skip
_activities = table("activities", column("contact_id", UUID), column("created_by_id", UUID), column("created_at"), column("type", String))

MEETING_DISPOSITIONS = {"demo_scheduled_booked", "meeting_confirmed"}
STOP_DISPOSITIONS = {"do_not_contact_dnc", "contact_poor_fit", "connected_not_interested"}
MEETING_FUNNEL = {"meeting_booked", "meeting_completed", "closed"}
MEETING_STATUSES = {"meeting_booked", "meeting_done", "in_pipeline"}
TOUCHES = ("email", "call", "linkedin", "whatsapp")


def contact_stop(row: Any) -> str | None:
    """Why this prospect must get no more outreach (a STOP_REASONS key), from their own record."""
    if getattr(row, "do_not_contact", False):
        return "do_not_contact"
    disposition, status = (row.call_disposition or "").lower(), (row.account_status or "").lower()
    funnel, email, linkedin = (row.sequence_status or "").lower(), (row.instantly_status or "").lower(), (row.linkedin_status or "").lower()
    if disposition == "do_not_contact_dnc" or status == "dnd":
        return "do_not_contact"
    if "unsubscribed" in (funnel, email):
        return "unsubscribed"
    if "bounced" in (funnel, email):
        return "bounced"
    if disposition in MEETING_DISPOSITIONS or funnel in MEETING_FUNNEL or status in MEETING_STATUSES or linkedin == "meeting_booked":
        return "meeting_booked"
    if disposition in STOP_DISPOSITIONS or "not_interested" in (funnel, status, email) or linkedin == "meeting_rejected":
        return "not_interested"
    if funnel == "replied":
        return "replied"
    return None


def stopped_for_good(p: Any = ProspectRecord) -> ColumnElement[bool]:
    """contact_stop in SQL, for counting across many. A bounce isn't here: a reviewed campaign carries on through one, with its calls and LinkedIn."""
    def lowered(field: Any) -> Any:
        return func.lower(func.coalesce(field, ""))
    disposition, status = lowered(p.call_disposition), lowered(p.account_status)
    funnel, email, linkedin = lowered(p.sequence_status), lowered(p.instantly_status), lowered(p.linkedin_status)
    return or_(
        p.do_not_contact.is_(True), disposition == "do_not_contact_dnc", status == "dnd", "unsubscribed" == funnel, "unsubscribed" == email,
        disposition.in_(MEETING_DISPOSITIONS), funnel.in_(MEETING_FUNNEL), status.in_(MEETING_STATUSES), linkedin == "meeting_booked",
        disposition.in_(STOP_DISPOSITIONS), funnel == "not_interested", status == "not_interested", email == "not_interested", linkedin == "meeting_rejected", funnel == "replied",
    )  # fmt: skip


async def stop_now(session: AsyncSession, enrollment: EnrollmentRecord, settings: dict) -> str | None:
    """Why ``enrollment`` must end now, or None. Checked before every send and every new task."""
    contact = await session.get(ProspectRecord, enrollment.contact_id)
    if contact is None:
        return "removed"
    if enrollment.replied_at:
        return "replied"
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    # A bad address only costs a reviewed campaign its email steps. LinkedIn and calls can still reach them, and prospecting looks for a new one.
    if (reason := contact_stop(contact)) and not (reason == "bounced" and sequence is not None and sequence.reviewed):
        return reason
    if contact.company_id is None:
        return None
    account = await session.get(AccountRecord, contact.company_id)
    if account is None or account.deleted_at is not None or (account.account_status or "").lower() in INACTIVE_STATUSES:
        return "account_disabled"
    since = enrollment.enrolled_at
    stops = {**settings, **((sequence.settings or {}) if sequence else {})}
    if stops.get("stop_on_meeting", True):
        booked = await session.scalar(select(func.count()).where(
            _meetings.c.company_id == contact.company_id, _meetings.c.created_at > since, _meetings.c.is_internal.is_not(True),
            func.coalesce(_meetings.c.status, "scheduled") != "cancelled",
        ))  # fmt: skip
        if booked:
            return "meeting_booked"
    if stops.get("stop_on_deal", True):
        opened = await session.scalar(select(func.count()).where(
            _deals.c.company_id == contact.company_id, _deals.c.created_at > since, _deals.c.deleted_at.is_(None)))  # fmt: skip
        if opened:
            return "deal_opened"
    return None


@dataclass
class Check:
    prospect_id: uuid.UUID
    name: str
    ok: bool
    reason: str | None = None
    # Something to know that doesn't stop them joining.
    note: str | None = None
    # Their account has already bought: a rep can pick them, but nothing starts on its own or comes ticked.
    customer: bool = False


SENDABLE_GRADES = frozenset({"A", "B"})
# Prospecting found their address at another company. Studio says other_company, which doesn't fit the 12-character column.
EMAIL_ELSEWHERE = "elsewhere"
# Calls and LinkedIn can still reach these people.
UNSENDABLE_EMAIL_STATUSES = frozenset({"bounced", EMAIL_ELSEWHERE})


def can_be_emailed(contact: Any) -> bool:
    """A campaign only emails a work address graded A or B that hasn't bounced (spec 20.5). An email from before grades has none, and counts as B.
    A check that confirmed this address, or a rep choosing to send to it anyway, settles the rest (spec 38). Nothing settles a bounce or do not contact."""
    if not (contact.email or "").strip() or contact.do_not_contact or contact.email_status == "bounced":
        return False
    good = contact.email_grade is None or contact.email_grade in SENDABLE_GRADES
    return email_doubts.settled(contact) or (not is_personal_mail(contact.email) and good and contact.email_status not in UNSENDABLE_EMAIL_STATUSES)


def senior_enough(contact: Any) -> bool:
    """What a campaign starts on by itself: Director and above, or someone tagged a champion. A rep can add anyone."""
    return contact.buying_role == "champion" or director_or_above(contact.title)


BELOW_DIRECTOR = "Below Director and not a champion, so a campaign doesn't start on them by itself."


def recent_touches(people: list[uuid.UUID], since: datetime) -> Any:
    """Who among these has had an email, call or LinkedIn touch since then, from anyone."""
    return select(_activities.c.contact_id).where(_activities.c.contact_id.in_(people), _activities.c.created_at > since, _activities.c.type.in_(TOUCHES)).distinct()


def history_hold(contact: Any, now: datetime) -> str | None:
    """What their campaign history says about starting something new (spec 31.6): emailed lately, or a good reply a person should answer."""
    if contact.cooldown_until and contact.cooldown_until > now.date():
        return f"In cool-down until {contact.cooldown_until:%d %b}: they were emailed recently."
    touched = contact.last_touched_at
    if contact.history_outcome == "replied_positive" and touched and now - touched < timedelta(days=90):
        return "They replied well recently, so follow up personally."
    return None


def may_enroll(actor_id: uuid.UUID, is_admin: bool, contact: ProspectRecord, account: AccountRecord | None) -> bool:
    """Admins, or the prospect's or its account's AE or SDR: enrolling changes the prospect's outreach."""
    owners = {contact.assigned_to_id, contact.sdr_id, *((account.assigned_to_id, account.sdr_id) if account else ())}
    return is_admin or actor_id in owners


async def checks(session: AsyncSession, *, actor_id: uuid.UUID, is_admin: bool, prospect_ids: list[uuid.UUID], emails: bool,
                 settings: dict, send_as: str | None = None, reviewed: bool = False, everyone: bool = False, automatic: bool = False) -> list[Check]:  # fmt: skip
    """Whether each person can join a sequence now, and if not, why, in plain words. A teammate's recent touch blocks
    them; the touches of whoever would send (the actor, or the SDR or AE an admin sends as) don't. Adding everyone at
    an account leaves out people on its open deals, and nothing automatic takes a customer's people."""
    contacts = {c.id: c for c in (await session.scalars(select(ProspectRecord).where(ProspectRecord.id.in_(prospect_ids)))).all()}
    account_ids = {c.company_id for c in contacts.values() if c.company_id}
    accounts = {a.id: a for a in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(account_ids)))).all()} if account_ids else {}
    busy = dict((await session.execute(
        select(EnrollmentRecord.contact_id, SequenceRecord.name).join(SequenceRecord, SequenceRecord.id == EnrollmentRecord.sequence_id)
        .where(EnrollmentRecord.contact_id.in_(prospect_ids), EnrollmentRecord.status.in_(OPEN_ENROLLMENT))
    )).all())  # fmt: skip
    pipeline = await stages.load(session)
    open_deals = (await session.execute(
        select(_deals.c.company_id, _deals.c.assigned_to_id, _deals.c.name, _deals.c.stage).where(
            _deals.c.company_id.in_(account_ids), _deals.c.deleted_at.is_(None), _deals.c.stage.not_in(pipeline.closed_ids))
    )).all() if account_ids else []  # fmt: skip
    deals_by_account: dict[uuid.UUID, list[Any]] = {}
    for row in open_deals:
        deals_by_account.setdefault(row.company_id, []).append(row)
    customers = await customers_among(session, account_ids)
    on_open_deal = dict((await session.execute(
        select(_deal_contacts.c.contact_id, _deals.c.name).select_from(_deal_contacts.join(_deals, _deals.c.id == _deal_contacts.c.deal_id))
        .where(_deal_contacts.c.contact_id.in_(prospect_ids), _deals.c.deleted_at.is_(None), _deals.c.stage.not_in(pipeline.closed_ids))
    )).all()) if everyone else {}  # fmt: skip
    late_stages = set(outreach_settings(settings)["late_stages"])
    days = int(settings.get("recent_contact_days") or 0)
    recent: dict[uuid.UUID, list[Any]] = {}
    if days > 0:
        since = datetime.utcnow() - timedelta(days=days)
        rows = (await session.execute(
            select(_activities.c.contact_id, _activities.c.created_by_id, func.max(_activities.c.created_at).label("at"))
            .where(_activities.c.contact_id.in_(prospect_ids), _activities.c.created_at > since, _activities.c.type.in_(TOUCHES),
                   _activities.c.created_by_id.is_not(None), _activities.c.created_by_id != actor_id)
            .group_by(_activities.c.contact_id, _activities.c.created_by_id)
        )).all()  # fmt: skip
        for row in rows:
            recent.setdefault(row.contact_id, []).append(row)
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(
        UserRecord.id.in_({r.created_by_id for touches in recent.values() for r in touches})))).all()) if recent else {}  # fmt: skip

    out = []
    for prospect_id in prospect_ids:
        contact = contacts.get(prospect_id)
        if contact is None:
            out.append(Check(prospect_id, "Unknown prospect", False, "This prospect doesn't exist any more."))
            continue
        name = " ".join(p for p in (contact.first_name, contact.last_name) if p) or contact.email or "Prospect"
        account = accounts.get(contact.company_id) if contact.company_id else None
        deals = deals_by_account.get(contact.company_id, []) if contact.company_id else []
        sender = sender_for(actor_id, is_admin, send_as, contact, account)
        touched = sorted((r for r in recent.get(prospect_id, []) if r.created_by_id != sender), key=lambda r: r.at, reverse=True)
        reason = note = None
        stop = contact_stop(contact)
        if reviewed:
            # A bad address only costs them the email steps, and the rest of the campaign can still reach them.
            stop = None if stop == "bounced" else stop
            if (contact.email or "").strip() and not can_be_emailed(contact) or not (contact.email or "").strip():
                note = "No A or B email, so the email steps are skipped."
        late = next((deal for deal in deals if deal.stage in late_stages), None) if reviewed else None
        if not may_enroll(actor_id, is_admin, contact, account):
            reason = "Only their AE or SDR, or an admin, can add them."
        elif prospect_id in busy:
            reason = f"Already in “{busy[prospect_id]}”."
        elif hold := history_hold(contact, datetime.utcnow()):
            reason = hold
        elif stop:
            reason = {"do_not_contact": "Marked do not contact.", "unsubscribed": "Opted out of email.", "bounced": "Their email bounced.",
                      "meeting_booked": "A meeting is already booked.", "not_interested": "Marked not interested.",
                      "replied": "They've already replied."}[stop]  # fmt: skip
        elif emails and not (contact.email or "").strip():
            reason = "No email address, and this sequence sends email."
        elif (contact.instantly_status or "").lower() == "pushed":
            reason = "In an Instantly campaign."
        elif account is not None and (account.account_status or "").lower() in INACTIVE_STATUSES:
            reason = "Their account is set aside."
        elif prospect_id in on_open_deal:
            reason = f"On an open deal ({on_open_deal[prospect_id]})."
        elif automatic and contact.company_id in customers:
            reason = "Their account is a customer."
        elif automatic and not senior_enough(contact):
            reason = BELOW_DIRECTOR
        elif late is not None:
            reason = f"Their account has a deal in a late stage ({late.name})."
        elif deals and not any(d.assigned_to_id == actor_id for d in deals):
            reason = f"Their account has an open deal ({deals[0].name})."
        elif touched:
            reason = f"{names.get(touched[0].created_by_id, 'A teammate')} contacted them on {touched[0].at:%d %b}."
        customer = contact.company_id in customers
        note = note or ("Their account is a customer." if customer else None) or (None if senior_enough(contact) else f"{BELOW_DIRECTOR} You can still add them.")
        out.append(Check(prospect_id, name, reason is None, reason, note if reason is None else None, customer))
    return out


def owners_of(contact: ProspectRecord, account: AccountRecord | None) -> list[uuid.UUID]:
    """Who works this prospect, SDR first: the default sender when a manager enrolls someone else's prospect."""
    ordered = [contact.sdr_id, contact.assigned_to_id, *((account.sdr_id, account.assigned_to_id) if account else ())]
    return [owner for owner in dict.fromkeys(ordered) if owner]


def sender_for(actor_id: uuid.UUID, is_admin: bool, send_as: str | None, contact: ProspectRecord, account: AccountRecord | None) -> uuid.UUID:
    """Whose mailbox sends: the actor's own, or each prospect's SDR or AE with "owner", which is also an admin's default
    for people they don't work themselves (so replies and the call and LinkedIn tasks reach whoever works them)."""
    owners = owners_of(contact, account)
    if send_as == "owner" or (send_as is None and is_admin and actor_id not in owners):
        return next(iter(owners), actor_id)
    return actor_id


def is_reply_from_company(sender_domain: str, account_domain: str | None) -> bool:
    domain = (account_domain or "").lower().removeprefix("www.")
    return bool(domain) and (sender_domain == domain or sender_domain.endswith(f".{domain}"))

