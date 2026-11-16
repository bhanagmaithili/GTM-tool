"""One object with everything an agent should know about a person, an account or a deal (spec section 27).

The outreach drafter, the reply agent, the prospecting agent and the deal assistant all read this. Engagement stays
empty until that feature exists; the field is here now so what calls this needn't change when it does.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, String, Text, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import stage_notes
from gtm.modules.deals.models import DealRecord
from gtm.modules.events.models import EventParticipationRecord, EventRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.mailboxes import privacy
from gtm.modules.outreach import pause_notes
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospect_runs.payload import latest_research
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import account_check
from gtm.platform.identity import UserRecord

SIGNAL_WINDOW = timedelta(days=90)
MAX_TOUCHES = 200
# A synced email is stored whole (spec 53.3); the context keeps what it had before.
BODY_CHARS = 2000
DETAIL_CHARS = 400
# What a sender may say about the interest, by these names (the plan asks senders to use them): the event and its topic, the content asked for, notes.
LEAD_DETAIL_KEYS = frozenset({"event", "event_name", "topic", "topics", "session", "notes", "note", "asset", "content", "content_title", "content_asked", "offer", "interest", "use_case", "product", "campaign"})
MAX_MEETINGS = 50
_MATCH_CALL = timedelta(hours=3)
_RESEARCH_FIELDS = ("verdict", "tier", "icp_fit", "intent", "reason", "fit_type", "category", "key_signals", "icp_why", "intent_why")
# On the account from the old research or a rep's edits, not from today's agents, so it's labelled that way for whoever reads it.
_OLDER_RESEARCH_FIELDS = ("account_thesis", "why_now", "beacon_angle")
_CONTACT_FIELDS = (
    "first_name", "last_name", "title", "seniority", "email", "phone", "linkedin_url", "persona", "buying_role", "persona_match", "prospect_status", "email_grade", "email_source", "email_status", "phone_type", "phone_source",
    "phone_status", "role_verified_at", "prospected_at", "rank", "why_this_person", "evidence_url", "do_not_contact", "do_not_contact_reason", "do_not_contact_at", "timezone", "last_touched_at", "touch_count", "last_channel", "history_outcome", "cooldown_until", "past_companies", "sequence_status", "linkedin_status",
)  # fmt: skip
_TOUCH_TYPES = ("email", "call", "linkedin", "whatsapp", "sms")

_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("type", String), column("medium", String), column("source", String), column("content", Text), column("ai_summary", Text), column("created_at"), column("created_by_id", UUID(as_uuid=True)),
    column("contact_id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("call_outcome", String), column("email_subject", String), column("email_from", String), column("email_to", Text), column("email_cc", Text), column("email_bcc", Text), column("metadata", JSONB),
)  # fmt: skip
_recordings = table("call_recordings", column("contact_id", UUID(as_uuid=True)), column("ai_disposition", String), column("ai_summary", Text), column("created_at"), column("deleted_at"))
_meetings = table("meetings", column("title", String), column("deal_id", UUID(as_uuid=True)), column("owner_user_id", UUID(as_uuid=True)), column("synced_by_user_id", UUID(as_uuid=True)), column("company_id", UUID(as_uuid=True)), column("scheduled_at"), column("status", String), column("ai_summary", Text), column("is_internal"), column("attendees", JSONB), column("manually_linked", Boolean))
AUTOMATIC_MAIL = frozenset({"gmail_sync", "personal_email_sync"})  # mail a sync filed, which can be filed on the wrong deal
_runs = table("sequence_step_runs", column("activity_id", UUID(as_uuid=True)), column("step_number"))


def _iso(value: Any) -> str | None:
    """Times here are UTC with no zone on them, so whoever reads this is told."""
    if isinstance(value, datetime):
        return value.isoformat() + ("Z" if value.tzinfo is None else "")
    return str(value) if value else None


def _json_safe(value: Any) -> Any:
    return _iso(value) if isinstance(value, datetime) else value


def _meta(row: Any) -> dict[str, Any]:
    return row.metadata if isinstance(row.metadata, dict) else {}


def _is_inbound(row: Any, contact_emails: set[str]) -> bool:
    event = str(_meta(row).get("event") or "")
    return event in ("reply_received", "email_replied") or (bool(row.email_from) and row.email_from.strip().lower() in contact_emails)


async def _account(session: AsyncSession, company: AccountRecord) -> dict[str, Any]:
    row = await latest_research(session, company.id)
    research = row.research if row is not None and isinstance(row.research, dict) else {}
    return {
        "company_id": str(company.id), "name": company.name, "domain": company.domain, "research_summary": {name: research[name] for name in _RESEARCH_FIELDS if research.get(name) not in (None, "", [])},
        "older_research": {name: getattr(company, name) for name in _OLDER_RESEARCH_FIELDS if getattr(company, name)},
        "bucket": research.get("bucket"), "motion": row.motion if row is not None else None, "lead_package": row.lead_package if row is not None else None, "personas": research.get("personas") if isinstance(research.get("personas"), list) else [],
        "prospected_at": _iso(company.prospected_at),
    }  # fmt: skip


async def _signals(session: AsyncSession, company: AccountRecord | None, contact: ProspectRecord | None, deal: DealRecord | None, now: datetime) -> list[dict[str, Any]]:
    who = []
    if company is not None:
        who.append(IntentSignalRecord.company_id == company.id)
        if company.domain:
            who.append(IntentSignalRecord.domain == company.domain)
    if contact is not None:
        who.append(IntentSignalRecord.contact_id == contact.id)
    if deal is not None:
        who.append(IntentSignalRecord.deal_id == deal.id)
    if not who:
        return []
    rows = (await session.scalars(select(IntentSignalRecord).where(or_(*who), IntentSignalRecord.created_at >= now - SIGNAL_WINDOW).order_by(IntentSignalRecord.created_at.desc()))).all()
    return [
        {"source": row.source, "type": row.type, "polarity": row.polarity, "strength": row.strength, "is_trigger": row.is_trigger, "detail": row.detail, "person": row.person, "date": row.date, "source_url": row.source_url, "seen_at": _iso(row.created_at)}
        for row in rows
    ]  # fmt: skip


async def _events(session: AsyncSession, company_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(EventParticipationRecord, EventRecord).join(EventRecord, EventRecord.id == EventParticipationRecord.event_id)
        .where(EventParticipationRecord.company_id == company_id, EventParticipationRecord.confirmed.is_(True), EventParticipationRecord.rejected.is_(False)).order_by(EventRecord.date_start.desc().nulls_last())
    )  # fmt: skip
    return [{"name": event.name, "date": _iso(event.date_start), "location": event.location, "role": item.role, "edition_year": item.edition_year, "source_url": item.source_url} for item, event in rows.all()]


async def _activity_parts(session: AsyncSession, contact_ids: list[uuid.UUID], deal_ids: list[uuid.UUID], contact_emails: set[str], seen_by: privacy.Viewer) -> dict[str, list[dict[str, Any]]]:
    empty: dict[str, list[dict[str, Any]]] = {"touches": [], "replies": [], "calls": []}
    who = [*([_activities.c.contact_id.in_(contact_ids)] if contact_ids else []), *([_activities.c.deal_id.in_(deal_ids)] if deal_ids else [])]
    if not who:
        return empty
    channel = func.coalesce(_activities.c.medium, _activities.c.type)
    accounts = await account_check.load(session, deal_ids)

    def ours(row: Any) -> bool:
        """Mail a sync filed on a deal for other accounts' people is not this account's history."""
        account = accounts.get(row.deal_id)
        return account is None or (row.source or "") not in AUTOMATIC_MAIL or account.mail_belongs(row.contact_id, row.email_from, row.email_to, row.email_cc)

    query = (
        select(_activities, _runs.c.step_number).outerjoin(_runs, _runs.c.activity_id == _activities.c.id).where(or_(*who), or_(_activities.c.type.in_(_TOUCH_TYPES), channel.in_(_TOUCH_TYPES)))
        # Only mail clearly mapped to the account reaches the AI (gtm.modules.mailboxes.privacy).
        .where(privacy.emails_seen(_activities, seen_by))
        .order_by(_activities.c.created_at.desc())
    )  # fmt: skip
    rows = await account_check.first_kept(session, query, MAX_TOUCHES, ours)
    authors = {row.created_by_id for row in rows if row.created_by_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(authors)))).tuples().all()) if authors else {}
    recordings = (await session.execute(select(_recordings).where(_recordings.c.contact_id.in_(contact_ids), _recordings.c.deleted_at.is_(None)).order_by(_recordings.c.created_at.desc()))).all() if contact_ids else []
    for row in rows:
        meta = _meta(row)
        inbound = _is_inbound(row, contact_emails)
        kind = row.medium or row.type
        if meta.get("event") in ("email_opened", "email_link_clicked"):
            continue
        empty["touches"].append({
            "channel": kind, "direction": "in" if inbound else "out", "date": _iso(row.created_at), "subject": row.email_subject or meta.get("subject"), "body": (row.content or meta.get("body") or "")[:BODY_CHARS] or None, "step_index": row.step_number,
            "rep": names.get(row.created_by_id),
        })  # fmt: skip
        if inbound:
            empty["replies"].append({"date": _iso(row.created_at), "category": meta.get("reply_category"), "summary": row.ai_summary, "text": (row.content or meta.get("body") or "")[:BODY_CHARS] or None})
        if row.type == "call":
            summary = row.ai_summary or next((item.ai_summary for item in recordings if item.ai_summary and abs(item.created_at - row.created_at) <= _MATCH_CALL), None)
            empty["calls"].append({"date": _iso(row.created_at), "disposition": meta.get("call_disposition") or row.call_outcome, "ai_summary": summary})
    return empty


async def _drafts(session: AsyncSession, contact_ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    """What reps approved, against what was drafted, so whoever writes next can learn from the difference."""
    if not contact_ids:
        return []
    rows = (await session.scalars(
        select(OutreachDraftRecord).where(OutreachDraftRecord.contact_id.in_(contact_ids), OutreachDraftRecord.status.in_(("approved", "scheduled", "sent"))).order_by(OutreachDraftRecord.approved_at.desc().nulls_last()).limit(MAX_TOUCHES)
    )).all()  # fmt: skip
    return [{"channel": row.channel, "step_index": row.step_index, "status": row.status, "generated_body": row.generated_body, "final_body": row.body, "edited": row.edited, "approved_at": _iso(row.approved_at), "sent_at": _iso(row.sent_at)} for row in rows]


async def _meetings_of(session: AsyncSession, company_id: uuid.UUID, seen_by: privacy.Viewer) -> list[dict[str, Any]]:
    account = await account_check.load_company(session, company_id)
    query = select(_meetings).where(_meetings.c.company_id == company_id, _meetings.c.is_internal.is_not(True), func.coalesce(_meetings.c.status, "scheduled") != "cancelled",
                                    privacy.meetings_seen(_meetings, seen_by)).order_by(_meetings.c.scheduled_at.desc().nulls_last())
    rows = await account_check.first_kept(session, query, MAX_MEETINGS, lambda r: account.meeting_belongs(r.attendees, r.manually_linked))  # a call linked to the wrong account stays in the data
    return [{"date": _iso(row.scheduled_at), "title": row.title, "summary": row.ai_summary} for row in rows]


def _contact_view(contact: ProspectRecord) -> dict[str, Any]:
    return {"contact_id": str(contact.id), "name": contact.name, **{name: _json_safe(getattr(contact, name)) for name in _CONTACT_FIELDS}}


async def _build(session: AsyncSession, company: AccountRecord | None, contact: ProspectRecord | None, deal: DealRecord | None, now: datetime) -> dict[str, Any]:
    people = list((await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == company.id).order_by(ProspectRecord.rank.asc().nulls_last(), func.lower(ProspectRecord.first_name))))) if company is not None else []
    others = [person for person in people if contact is None or person.id != contact.id]
    deals = list((await session.scalars(select(DealRecord.id).where(DealRecord.company_id == company.id, DealRecord.deleted_at.is_(None))))) if company is not None else []
    if deal is not None and deal.id not in deals:
        deals.append(deal.id)
    # A person's own view is theirs alone. An account's or deal's covers everyone on it.
    contact_ids = [contact.id] if contact is not None else [person.id for person in people]
    deal_ids = [] if contact is not None else deals
    emails = {person.email.strip().lower() for person in ([contact] if contact is not None else people) if person.email}
    # Shared with the team: only clearly mapped mail and meetings reach what the agents write (gtm.modules.mailboxes.privacy).
    owner = deal or contact or company
    seen_by = await privacy.for_record(session, getattr(owner, "assigned_to_id", None), getattr(owner, "sdr_id", None)) if owner is not None else privacy.NOBODY
    parts = await _activity_parts(session, contact_ids, deal_ids, emails, seen_by)
    notes = await stage_notes.for_agents(session, {company.id}) if company is not None else {}
    return {
        "account": await _account(session, company) if company is not None else None,
        "contact": _contact_view(contact) if contact is not None else None,
        "other_contacts": [{"contact_id": str(person.id), "name": person.name, "title": person.title, "buying_role": person.buying_role, "status": person.prospect_status} for person in others],
        "signals": await _signals(session, company, contact, deal, now),
        "events": await _events(session, company.id) if company is not None else [],
        "touches": parts["touches"],
        "drafts": await _drafts(session, contact_ids),
        "pauses": await pause_notes.for_context(session, contact_ids),
        "replies": parts["replies"],
        "calls": parts["calls"],
        "engagement": [],
        "stage_notes": notes.get(company.id, []) if company is not None else [],
        "meetings": await _meetings_of(session, company.id, seen_by) if company is not None else [],
    }


async def research_of(session: AsyncSession, company_id: uuid.UUID, deal_id: uuid.UUID | None, now: datetime) -> dict[str, Any] | None:
    """Just what the agents found about the account: the Sourcing Qualifier's research, the Intent agent's signals and the events."""
    company = await session.get(AccountRecord, company_id)
    if company is None or company.deleted_at is not None:
        return None
    deal = await session.get(DealRecord, deal_id) if deal_id else None
    return {"account": await _account(session, company), "signals": await _signals(session, company, None, deal, now), "events": await _events(session, company.id)}


async def _inbound_lead(session: AsyncSession, contact_id: uuid.UUID) -> dict[str, Any] | None:
    """Where an inbound person came from (the lead matched by prospect_id), so a draft can answer what they asked for instead of reading as a cold touch."""
    from gtm.modules.intake.models import InboundLeadRecord
    from gtm.modules.intake.service import _origin

    lead = await session.scalar(select(InboundLeadRecord).where(InboundLeadRecord.prospect_id == contact_id).order_by(InboundLeadRecord.received_at.desc()).limit(1))
    if lead is None:
        return None
    from gtm.modules.intake.sequence_start import lead_type

    channel = (lead.channel or "").strip()
    kind = lead_type(lead.channel, lead.form, lead.raw)
    event = channel.split(":", 1)[1].strip() if channel.lower().startswith("events:") and ":" in channel else None
    # Only what a sender says about the interest itself, by name: never contact details, and nothing the drafter could not safely quote.
    details = {key: str(value).strip()[:DETAIL_CHARS] for key, value in (lead.raw or {}).items() if key.lower() in LEAD_DETAIL_KEYS and isinstance(value, (str, int, float)) and str(value).strip()}
    return {
        "origin": _origin(lead), "lead_type": kind, "form": lead.form, "channel": lead.channel, "event": event or (lead.form if kind == "event" else None),
        "message": (lead.message or "")[:BODY_CHARS] or None, "details": details or None, "title": lead.title, "received_at": _iso(lead.received_at),
    }


async def for_contact(session: AsyncSession, contact_id: uuid.UUID, now: datetime) -> dict[str, Any] | None:
    contact = await session.get(ProspectRecord, contact_id)
    if contact is None:
        return None
    built = await _build(session, await session.get(AccountRecord, contact.company_id) if contact.company_id else None, contact, None, now)
    lead = await _inbound_lead(session, contact.id)
    return {**built, "inbound_lead": lead} if lead is not None else built  # only a person who came in as a lead has this block


async def for_account(session: AsyncSession, company_id: uuid.UUID, now: datetime) -> dict[str, Any] | None:
    company = await session.get(AccountRecord, company_id)
    if company is None or company.deleted_at is not None:
        return None
    return await _build(session, company, None, None, now)


async def for_deal(session: AsyncSession, deal_id: uuid.UUID, now: datetime) -> dict[str, Any] | None:
    deal = await session.get(DealRecord, deal_id)
    if deal is None or deal.deleted_at is not None:
        return None
    built = await _build(session, await session.get(AccountRecord, deal.company_id) if deal.company_id else None, None, deal, now)
    return {**built, "deal": {"deal_id": str(deal.id), "name": deal.name, "stage": deal.stage}}
