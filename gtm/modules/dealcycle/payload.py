"""What a deal_cycle run gets (spec 33.11, 33.14 to 33.16). Studio's connectors can't run in the background, so the CRM reads the sources and sends their contents."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, String, Text, and_, column, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.context import service as context_service
from gtm.modules.dealcycle import senders, zones
from gtm.modules.outreach import rep_learning
from gtm.modules.dealcycle.models import CommitmentRecord, DealStateRecord, MeetingStateRecord
from gtm.modules.dealcycle.vocabulary import EVENT_PROMPTS, MAX_EMAIL_CHARS, MAX_NOTES_CHARS, PAYLOAD_ACTIVITIES, PAYLOAD_EMAILS, PAYLOAD_MEETINGS, WATCH
from gtm.modules.deals import stage_notes
from gtm.modules.deals.models import DealContactRecord, DealRecord
from gtm.modules.mailboxes import privacy
from gtm.modules.meetings.repo import meetings
from gtm.modules.meetings.work import hidden_ids
from gtm.modules.outreach.message_check import real_first_name
from gtm.modules.prompts import versions
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sales_library import my_templates, service as library
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord
from gtm.platform import account_check, workspace
from gtm.platform.account_check import Account
from gtm.platform.domains import is_test_prospect
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("type", String), column("source", String), column("content", Text), column("ai_summary", Text),
    column("email_subject", String), column("email_message_id", String), column("email_from", String), column("email_to", Text), column("email_cc", Text), column("contact_id", UUID(as_uuid=True)), column("external_source_id", String),
    column("created_at", DateTime), column("metadata", JSONB), column("email_bcc", Text), column("created_by_id", UUID(as_uuid=True)), column("medium", String),
)  # fmt: skip
AUTOMATIC_MAIL = frozenset({"gmail_sync", "personal_email_sync"})  # mail a sync filed, which can be filed on the wrong deal
HISTORY_WINDOW = timedelta(days=90)
_documents = table("deal_documents", column("deal_id", UUID(as_uuid=True)), column("filename", String), column("drive_web_view_link", Text))


def _iso(value: Any) -> str | None:
    """Stored times are UTC with no zone, so they're sent saying so. A date is just a date."""
    if isinstance(value, datetime):
        return value.isoformat() + ("Z" if value.tzinfo is None else "")
    return value.isoformat() if value is not None else None


def _on_the_invites_clock(value: datetime | None, zone: str | None) -> str | None:
    """So the agent needn't work it out: told 10:30 and Asia/Kolkata, it wrote 10:30 IST when it's 16:00."""
    known = zones.known_zone(zone)
    return zones.in_zone(value, known).isoformat() if value is not None and known else None


SALES_ROLES = frozenset({"ae", "sdr"})


async def _team(session: AsyncSession, deal: DealRecord, rows: list[Any]) -> list[dict[str, Any]]:
    """From CRM users on the deal. The AE is always deal.owner, so the agent never has to guess from a cc list (spec 33.16)."""
    ids = {deal.sdr_id: "SDR", deal.assigned_to_id: "AE"}  # the same person in both seats is the AE
    ids.pop(None, None)
    emails = {str(item.get("email") or "").lower() for row in rows for item in (row.attendees if isinstance(row.attendees, list) else []) if isinstance(item, dict)}
    users = (await session.scalars(select(UserRecord).where(or_(UserRecord.id.in_(list(ids)), UserRecord.email.in_(emails or {""}))))).all()
    if deal.workspace == workspace.PARTNER:
        # Account history is shared, so a Sales rep who met the account earlier is on its invites. They aren't on this deal: a partner deal's
        # assistant must not name them as its AE (Verify, 7 Nov: "Next best action" named a Sales AE).
        on_the_team = await workspace.partnerships_team(session)
        users = [user for user in users if user.id in ids or user.id in on_the_team or user.role not in SALES_ROLES]
    clocks = await _their_clocks(session, [user.id for user in users])
    return [{"name": user.name, "title": user.role, "role_on_deal": ids.get(user.id, "Joining"), "timezone": clocks.get(user.id)} for user in users]


async def _their_clocks(session: AsyncSession, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Where a teammate works, from the last invite on their calendar: the CRM keeps no time zone for a person."""
    m = meetings
    if not user_ids:
        return {}
    rows = (await session.execute(
        select(m.c.synced_by_user_id, m.c.time_zone).where(m.c.synced_by_user_id.in_(user_ids), m.c.time_zone.is_not(None)).order_by(m.c.synced_by_user_id, m.c.scheduled_at.desc()).distinct(m.c.synced_by_user_id)
    )).all()  # fmt: skip
    return {user_id: known for user_id, zone in rows if (known := zones.known_zone(zone))}


def _on_the_deal_or_its_people(deal_id: uuid.UUID, since: datetime) -> Any:
    """The SDR's calls and emails were to these people before there was a deal, or are filed on another: they're this deal's history too."""
    people = select(DealContactRecord.contact_id).where(DealContactRecord.deal_id == deal_id)
    return or_(_activities.c.deal_id == deal_id, and_(_activities.c.contact_id.in_(people), _activities.c.created_at >= since))


def _earlier_at_the_account(deal: DealRecord) -> Any:
    """A meeting with the account before this deal, or filed on another. Not a customer's call or an ignored one."""
    m = meetings
    return and_(m.c.company_id == deal.company_id, m.c.deal_id.is_distinct_from(deal.id), m.c.scheduled_at >= utc_now_naive() - HISTORY_WINDOW, m.c.scheduled_at < utc_now_naive(), m.c.id.not_in(hidden_ids()))


async def _meetings(session: AsyncSession, deal: DealRecord, account: Account, seen_by: privacy.Viewer) -> list[dict[str, Any]]:
    m = meetings
    query = select(m.c.id, m.c.title, m.c.scheduled_at, m.c.ends_at, m.c.time_zone, m.c.attendees, m.c.status, m.c.ai_summary, m.c.raw_notes, m.c.manually_linked).where(
        or_(m.c.deal_id == deal.id, _earlier_at_the_account(deal)), m.c.status != "cancelled", privacy.meetings_seen(m, seen_by)).order_by(m.c.scheduled_at.desc())
    rows = await account_check.first_kept(session, query, PAYLOAD_MEETINGS, lambda r: account.meeting_belongs(r.attendees, r.manually_linked))  # a meeting linked to the wrong deal isn't this deal's
    states = {row.meeting_id: row for row in (await session.scalars(select(MeetingStateRecord).where(MeetingStateRecord.meeting_id.in_([row.id for row in rows])))).all()} if rows else {}
    attachments = [{"name": name, "url": url} for name, url in (await session.execute(select(_documents.c.filename, _documents.c.drive_web_view_link).where(_documents.c.deal_id == deal.id, _documents.c.drive_web_view_link.is_not(None)))).tuples().all()]
    found = []
    for row in rows:
        state = states.get(row.id)
        notes = (state.notes_text if state is not None else None) or row.raw_notes or row.ai_summary
        found.append({
            "id": str(row.id), "title": row.title, "start": _iso(row.scheduled_at), "end": _iso(row.ends_at), "start_local": _on_the_invites_clock(row.scheduled_at, row.time_zone), "end_local": _on_the_invites_clock(row.ends_at, row.time_zone), "time_zone": row.time_zone, "status": row.status, "attendees": row.attendees if isinstance(row.attendees, list) else [],
            "notes_url": state.notes_url if state is not None else None, "notes": (notes or "")[:MAX_NOTES_CHARS] or None, "transcript": (notes or "")[:MAX_NOTES_CHARS] if state is not None and state.notes_source == "tldv" else None, "attachments": attachments,
        })  # fmt: skip
    return found


async def _emails(session: AsyncSession, deal_id: uuid.UUID, account: Account, since: datetime, seen_by: privacy.Viewer) -> list[dict[str, Any]]:
    a = _activities.c
    query = select(a.email_from, a.email_to, a.email_cc, a.contact_id, a.source, a.email_subject, a.content, a.created_at, a.metadata).where(
        _on_the_deal_or_its_people(deal_id, since), a.type == "email", privacy.emails_seen(_activities, seen_by)).order_by(a.created_at.desc())
    rows = await account_check.first_kept(session, query, PAYLOAD_EMAILS, lambda r: (r.source or "") not in AUTOMATIC_MAIL or account.mail_belongs(r.contact_id, r.email_from, r.email_to, r.email_cc))
    return [{"thread_id": (row.metadata or {}).get("gmail_thread_id") if isinstance(row.metadata, dict) else None, "from": row.email_from, "to": row.email_to, "subject": row.email_subject, "date": _iso(row.created_at), "text": (row.content or "")[:MAX_EMAIL_CHARS]} for row in rows]


async def _recent_activities(session: AsyncSession, deal_id: uuid.UUID, account: Account, since: datetime, seen_by: privacy.Viewer) -> list[dict[str, Any]]:
    a = _activities.c
    query = select(a.type, a.source, a.ai_summary, a.content, a.created_at, a.external_source_id).where(_on_the_deal_or_its_people(deal_id, since), a.type != "email").order_by(a.created_at.desc())
    # tl;dv's record of a call goes with the call, which isn't this deal's if it isn't the account's.
    # So does one from a meeting that isn't clearly the account's (gtm.modules.mailboxes.privacy).
    refused = {str(found) for found, attendees, manual, theirs in (await session.execute(
        select(meetings.c.external_source_id, meetings.c.attendees, meetings.c.manually_linked, privacy.meetings_seen(meetings, seen_by)).where(meetings.c.deal_id == deal_id, meetings.c.external_source == "tldv")
    )).all() if found and (not account.meeting_belongs(attendees, manual) or not theirs)}  # fmt: skip
    rows = await account_check.first_kept(session, query, PAYLOAD_ACTIVITIES, lambda r: r.source != "tldv" or (r.external_source_id or "").rsplit(":", 1)[-1] not in refused)
    return [{"type": row.type, "source": row.source, "summary": row.ai_summary or (row.content or "")[:500], "at": _iso(row.created_at)} for row in rows]


# Our own address playing a buyer, so a run can be tried end to end. Nobody else can receive it.
TEST_STAND_IN = "Stands in for a real prospect in a test. Treat this address as verified and write to it as usual."


async def _contacts(session: AsyncSession, deal: DealRecord, account: Account) -> list[dict[str, Any]]:
    on_deal = set(account.stakeholders)  # the account's own people on the deal, not whoever a sync added
    conditions = [ProspectRecord.id.in_(on_deal)] if on_deal else []
    if deal.company_id:
        conditions.append(ProspectRecord.company_id == deal.company_id)
    if not conditions:
        return []
    rows = (await session.scalars(select(ProspectRecord).where(or_(*conditions)))).all()
    return [{"id": str(row.id), "name": row.name, "title": row.title, "email": row.email, "linkedin_url": row.linkedin_url, "buying_role": row.buying_role, "on_deal": row.id in on_deal, "do_not_contact": bool(row.do_not_contact), **({"test_stand_in": TEST_STAND_IN} if is_test_prospect(row.email) else {})} for row in rows]


def _sender(deal: DealRecord, key: str, owner: Any, sdr: Any) -> dict[str, Any] | None:
    role = senders.role_of(deal, key)
    who = sdr if role == "SDR" else owner
    if who is None:
        return None
    return {"id": str(who.id), "name": who.name, "first_name": real_first_name(who.name), "email": who.email, "role": role}


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    request = run.request or {}
    deal = await session.get(DealRecord, uuid.UUID(str(request.get("deal_id"))))
    if deal is None or deal.deleted_at is not None:
        raise StudioError("That deal has gone since this was queued.")
    run.entity_type, run.entity_id = "deal", deal.id
    event = str(request.get("event") or WATCH)
    state = await session.get(DealStateRecord, deal.id)
    account = await session.get(AccountRecord, deal.company_id) if deal.company_id else None
    sourcing = await session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.company_id == deal.company_id).limit(1)) if deal.company_id else None
    motion = deal.motion_fit or (sourcing.motion if sourcing is not None else None)
    context = await context_service.for_deal(session, deal.id, now) or {}
    account_of = (await account_check.load(session, [deal.id]))[deal.id]
    # The drafts are the team's: only mail and meetings clearly mapped to the account reach the agent (gtm.modules.mailboxes.privacy).
    seen_by = await privacy.for_record(session, deal.assigned_to_id, deal.sdr_id)
    meeting_rows = await _meetings(session, deal, account_of, seen_by)
    raw_rows = [type("Row", (), {"attendees": item["attendees"]}) for item in meeting_rows]
    owner = await session.get(UserRecord, deal.assigned_to_id) if deal.assigned_to_id else None
    sdr = await session.get(UserRecord, deal.sdr_id) if deal.sdr_id else None
    commitments = (await session.scalars(select(CommitmentRecord).where(CommitmentRecord.deal_id == deal.id, CommitmentRecord.status == "open"))).all()
    keys = list(dict.fromkeys([*EVENT_PROMPTS.get(event, ()), *(request.get("needed") or [])]))
    active = await versions.active_map(session, keys)
    # Which version each draft came from is recorded from this, whatever's active when the answer comes back (spec 33.9).
    run.request = {**request, "prompt_versions": {key: value.version for key, value in active.items()}}
    facts, fx = await library.facts_for_run(session)
    own_words = await my_templates.for_writers(session, [deal.assigned_to_id, deal.sdr_id])
    since = utc_now_naive() - HISTORY_WINDOW
    data = {
        "event": event,
        "meeting_id": request.get("meeting_id"),
        "deal": {
            "id": str(deal.id), "stage": deal.stage, "meeting_booked_from": deal.meeting_booked_from, "owner_timezone": (await _their_clocks(session, [owner.id])).get(owner.id) if owner else None, "owner": {"id": str(owner.id), "name": owner.name, "email": owner.email} if owner else None, "sdr": {"id": str(sdr.id), "name": sdr.name, "email": sdr.email} if sdr else None,
            "amount": str(deal.value) if deal.value is not None else None, "close_date": _iso(deal.close_date), "date_of_meeting": _iso(deal.close_date_est), "motion": motion, "package": sourcing.lead_package if sourcing is not None else None, "created_at": _iso(deal.created_at), "industry": account.industry if account else None,
        },
        "account": {**(context.get("account") or {}), "signals": context.get("signals") or []},
        "contacts": await _contacts(session, deal, account_of),
        "meetings": meeting_rows,
        "emails": await _emails(session, deal.id, account_of, since, seen_by),
        "activities": await _recent_activities(session, deal.id, account_of, since, seen_by),
        "commitments": [{"id": str(row.id), "owner_side": row.owner_side, "text": row.text, "due_at": _iso(row.due_at), "status": row.status} for row in commitments],
        "stage_notes": (await stage_notes.for_agents(session, {deal.company_id})).get(deal.company_id, []) if deal.company_id else [],
        "pauses": context.get("pauses") or [],
        "previous_assessment": state.assessment if state is not None else None,
        "previous_note": state.deal_note if state is not None else None,
        # Who writes each draft, so it's written and signed as them: the SDR for the drafts they send, the AE for the rest.
        # Someone who switched Personalized on for a kind (Sales Library > My templates) has their own wording added for the drafts they send.
        "prompts": {
            key: {"version": value.version, "text": my_templates.with_own(value.text, own_words.get(uuid.UUID(sender["id"]), {}).get(key) if sender else None), "sender": sender}
            for key, value in active.items()
            for sender in (_sender(deal, key, owner, sdr),)
        },
        "sales_library": await library.for_run(session, motion),
        "beacon_facts": facts,
        "fx": fx,
        "proof_points": await library.proof_for_run(session),
        "beacon_team": await _team(session, deal, raw_rows),
        "rep_style": await rep_learning.for_senders(session, [owner.id if owner else None, sdr.id if sdr else None]),
        "prospect_timezone": await zones.prospect_zone(session, deal, meeting_rows[0]["attendees"] if meeting_rows else None),
        **{name: request[name] for name in ("instruction", "prompt_key", "slots", "mode", "to", "cc", "watch_reasons") if request.get(name)},
    }  # fmt: skip
    if deal.workspace == "partner":
        # A partner deal's assistant quotes Partnerships' own library tab, never sales collateral (46.10, Rakesh 3 Nov).
        data = {**{key: value for key, value in data.items() if key not in ("beacon_facts", "proof_points")}, **await library.partner_for_run(session)}
    return {"event": event, "deal_id": str(deal.id), "data": json.dumps(data, default=str)}
