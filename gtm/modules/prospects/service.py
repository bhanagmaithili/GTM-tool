"""Prospect queries: list, counts, options and the record. Its history is in ``history``."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.accounts import lifecycle as account_lifecycle
from gtm.modules.accounts.marketing import MARKETING, is_marketing_role
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospect_runs import domain_fit, email_views
from gtm.modules.prospect_runs.email_doubts import elsewhere
from gtm.modules.prospect_runs.vocabulary import CONFLICTS_KEY, PROSPECTING_KEY
from gtm.modules.prospects import assigned, campaigns, followups, lifecycle, repo, summary
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.repo import ProspectFilters
from gtm.modules.prospects import zone_trust
from gtm.modules.prospects.timezones import their_zone
from gtm.modules.prospects.schemas import (
    AccountRef,
    FieldConflict,
    PhoneNumber,
    ProspectDetail,
    ProspectListItem,
    ProspectNote,
    ProspectOptions,
    ProspectSort,
    ProspectSummary,
)
from gtm.modules.prospects.vocabulary import ENTITY
from gtm.modules.sequences.rules import can_be_emailed, never
from gtm.platform import picklists, workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.pagination import Page, PageParams
from gtm.platform.schemas import FieldSource, PersonRef
from gtm.platform.types import utc_now_naive

PROVENANCE_KEY = "_provenance"
SHEET_CONFLICTS_KEY = "migration_conflicts"


def _person(user: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=user.id, name=user.name) if user else None


def domain_mismatch(email: str | None, domain: str | None, aliases: list[str] | None, accepted: frozenset[str] = frozenset()) -> bool:
    """True when the prospect's email isn't on one of the account's domains, or a parent or subdomain of one. An account with no real domain can't say.
    ``accepted`` are the domains the AI check accepted for the account (prospect_runs/domain_fit.py), so this agrees with the flag on the cards."""
    if not email or not domain:
        return False
    return elsewhere(email, domain, aliases, accepted) is not None


def _when(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).removesuffix("Z")) if value else None
    except ValueError:
        return None


def provenance_of(prospect: ProspectRecord) -> dict[str, FieldSource]:
    data = prospect.enrichment_data if isinstance(prospect.enrichment_data, dict) else {}
    marks = data.get(PROVENANCE_KEY)
    if not isinstance(marks, dict):
        return {}
    out = {}
    for name, mark in marks.items():
        if isinstance(mark, dict) and mark.get("source"):
            out[name] = FieldSource(source=str(mark["source"]), at=_when(mark.get("at")))
    return out


def notes_of(prospect: ProspectRecord) -> list[ProspectNote]:
    """Notes the classic page keeps in ``enrichment_data.notes_log``, newest first."""
    data = prospect.enrichment_data if isinstance(prospect.enrichment_data, dict) else {}
    log = data.get("notes_log")
    entries = [e for e in log if isinstance(e, dict) and str(e.get("message") or "").strip()] if isinstance(log, list) else []
    notes = [ProspectNote(body=str(e["message"]).strip(), author=e.get("actor_name"), at=_when(e.get("at"))) for e in entries]
    return notes[::-1]


def _data(prospect: ProspectRecord) -> dict[str, Any]:
    return prospect.enrichment_data if isinstance(prospect.enrichment_data, dict) else {}


def conflicts_of(prospect: ProspectRecord) -> list[FieldConflict]:
    """What Studio and the reps' sheets found for fields a person had already set, kept beside them to check (spec 20.5)."""
    data = _data(prospect)
    studio = data.get(CONFLICTS_KEY)
    found = [FieldConflict(field=name, value=str(entry["studio"]), source="Studio") for name, entry in studio.items() if isinstance(entry, dict) and entry.get("studio")] if isinstance(studio, dict) else []
    sheets = data.get(SHEET_CONFLICTS_KEY)
    for entry in sheets if isinstance(sheets, list) else []:
        if isinstance(entry, dict) and entry.get("field") and entry.get("value"):
            found.append(FieldConflict(field=str(entry["field"]), value=str(entry["value"]), source=str(entry.get("from") or "A merged record")))
    return found


def _past_companies(prospect: ProspectRecord) -> list[str]:
    return [str(item["name"]) for item in prospect.past_companies or [] if isinstance(item, dict) and item.get("name")]


def _item_fields(p: ProspectRecord, account: AccountRef | None, owner, sdr, calls, touched, mismatch, worked_out) -> dict[str, Any]:
    return {
        "id": p.id,
        "name": p.name,
        "title": p.title,
        "email": p.email,
        "email_verified": bool(p.email_verified),
        "phone": p.phone,
        "linkedin_url": p.linkedin_url,
        "persona": p.persona,
        "seniority": p.seniority,
        "timezone": p.timezone,
        "timezone_source": zone_trust.source_of(p),
        "status": worked_out,
        "sequence_status": p.sequence_status,
        "call_disposition": p.call_disposition,
        "linkedin_status": p.linkedin_status,
        "account": account,
        "owner": _person(owner),
        "sdr": _person(sdr),
        "calls": int(calls or 0),
        "email_opens": int(p.email_open_count or 0),
        "events": list(p.events or []),
        "lead_origin": p.lead_origin,
        "marketing_channel": p.marketing_channel,
        "marketing_attribution": p.marketing_attribution or None,
        "domain_mismatch": mismatch,
        "last_touch_at": touched,
        "next_followup_at": p.next_followup_at,
        "created_at": p.created_at,
        "assigned_at": p.assigned_at,
        "buying_role": p.buying_role,
        "prospect_status": p.prospect_status,
        "email_grade": p.email_grade,
        "email_status": p.email_status or "unknown",
        "email_sendable": can_be_emailed(p),
        "do_not_contact": bool(p.do_not_contact),
        "phone_type": p.phone_type,
        "phone_status": p.phone_status or "unknown",
        "cooldown_until": p.cooldown_until,
    }


async def list_prospects(session: AsyncSession, filters: ProspectFilters, sort: ProspectSort, paging: PageParams):
    rows, total = await repo.list_page(session, filters, sort, paging.limit, paging.offset)
    items = []
    enrolled = await campaigns.current_for(session, [row[0].id for row in rows])
    fit = await domain_fit.lookup(session, {row[0].company_id for row in rows})
    in_partnerships = workspace.current() == workspace.PARTNER
    partner_dates = await assigned.partner_dates(session, {row[0].company_id for row in rows})
    for p, name, domain, aliases, status, owner, sdr, calls, touched, worked_out, account_origin, account_channel, account_events in rows:
        account = AccountRef(id=p.company_id, name=name, domain=domain, status=status, lead_origin=account_origin, marketing_channel=account_channel, events=list(account_events or [])) if p.company_id and name else None
        mismatch = domain_mismatch(p.email, domain, aliases, fit.aliases(p.company_id)) if account else False
        fields = _item_fields(p, account, owner, sdr, calls, touched, mismatch, worked_out)
        if in_partnerships:
            fields["assigned_at"] = partner_dates.get(p.company_id)  # their company's partner AE/SDR date, not the sales one on the row
        items.append(ProspectListItem(**fields, campaign=enrolled.get(p.id)))
    return Page(items=items, total=total, limit=paging.limit, offset=paging.offset)


async def summarize(session: AsyncSession, filters: ProspectFilters) -> ProspectSummary:
    return ProspectSummary(**await summary.summarize(session, filters))


async def get_options(session: AsyncSession) -> ProspectOptions:
    events = await session.scalars(
        select(func.unnest(ProspectRecord.events).label("event")).distinct().order_by("event").limit(500)
    )
    return ProspectOptions(
        statuses=await picklists.options(session, ENTITY, "status"),
        personas=await picklists.options(session, ENTITY, "persona"),
        sequence_statuses=await picklists.options(session, ENTITY, "sequence_status"),
        call_outcomes=await picklists.options(session, ENTITY, "call_disposition"),
        linkedin_statuses=await picklists.options(session, ENTITY, "linkedin_status"),
        account_statuses=await picklists.options(session, "account", "status"),
        events=[event for event in events if event],
    )


async def load(session: AsyncSession, prospect_id: uuid.UUID, *, lock: bool = False) -> ProspectRecord:
    prospect = await session.get(ProspectRecord, prospect_id, with_for_update=lock, populate_existing=lock)
    if prospect is None:
        raise NotFound("This prospect doesn't exist or was deleted.")
    return prospect


def may_edit(actor: Actor, assigned_to_id: uuid.UUID | None, sdr_id: uuid.UUID | None, lead_origin: str | None) -> bool:
    """Same rule as the legacy app: the prospect's AE or SDR, an admin, or the marketing role on a marketing prospect."""
    return actor.is_admin or (is_marketing_role(actor) and lead_origin == MARKETING) or actor.user_id in (assigned_to_id, sdr_id)


CONTACT_FIELDS = frozenset({"email", "phone", "additional_phones", "linkedin_url"})
_REPS = ("ae", "sdr")


def may_edit_contact(actor: Actor, assigned_to_id: uuid.UUID | None, sdr_id: uuid.UUID | None, lead_origin: str | None) -> bool:
    """Phone, email and LinkedIn (Rakesh, 5 Nov): any rep who sees the prospect fixes them, as they find them wrong on a call. Every change is logged."""
    return actor.role in _REPS or may_edit(actor, assigned_to_id, sdr_id, lead_origin)


async def ensure_can_edit_fields(session: AsyncSession, actor: Actor, prospect_id: uuid.UUID, fields: set[str]) -> ProspectRecord:
    """Contact fields alone: any rep. Anything else: the prospect's AE or SDR, or an admin."""
    if fields and fields <= CONTACT_FIELDS:
        prospect = await load(session, prospect_id)
        if not may_edit_contact(actor, prospect.assigned_to_id, prospect.sdr_id, prospect.lead_origin):
            raise Forbidden("Only a rep or an admin can change a prospect's phone, email or LinkedIn.")
        return prospect
    return await ensure_can_edit(session, actor, prospect_id)


async def ensure_can_edit(session: AsyncSession, actor: Actor, prospect_id: uuid.UUID) -> ProspectRecord:
    prospect = await load(session, prospect_id)
    if not may_edit(actor, prospect.assigned_to_id, prospect.sdr_id, prospect.lead_origin):
        raise Forbidden("Only the prospect's AE or SDR, or an admin, can edit this prospect.")
    return prospect


async def get_prospect(session: AsyncSession, prospect_id: uuid.UUID) -> ProspectDetail:
    owner, sdr = aliased(UserRecord), aliased(UserRecord)
    row = (
        await session.execute(
            select(ProspectRecord, AccountRecord, owner, sdr, repo.call_attempts(), repo.last_touch(), lifecycle.worked_out_status(), account_lifecycle.worked_out_status())
            .outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
            .outerjoin(owner, owner.id == ProspectRecord.assigned_to_id)
            .outerjoin(sdr, sdr.id == ProspectRecord.sdr_id)
            .where(ProspectRecord.id == prospect_id)
        )
    ).first()
    if row is None:
        raise NotFound("This prospect doesn't exist or was deleted.")
    p, a, owner_user, sdr_user, calls, touched, worked_out, account_status = row
    account = None
    if a is not None and a.deleted_at is None:
        account = AccountRef(id=a.id, name=a.name, domain=a.domain, status=account_status, lead_origin=a.lead_origin, marketing_channel=a.marketing_channel, events=list(a.events or []))
    mismatch = domain_mismatch(p.email, a.domain, a.additional_domains, (await domain_fit.lookup(session, [a.id])).aliases(a.id)) if account else False
    phones = [
        PhoneNumber(number=str(item.get("number")), label=item.get("label"))
        for item in (p.additional_phones or [])
        if isinstance(item, dict) and item.get("number")
    ]
    fields = _item_fields(p, account, owner_user, sdr_user, calls, touched, mismatch, worked_out)
    fields["campaign"] = (await campaigns.current_for(session, [p.id])).get(p.id)
    prospecting = _data(p).get(PROSPECTING_KEY)
    prospecting = prospecting if isinstance(prospecting, dict) else {}
    if p.next_followup_at is not None:
        # An email, a LinkedIn or WhatsApp message or a meeting since it was set has met it: nothing is scheduled any more.
        met = await session.scalar(select(followups.handled(ProspectRecord.__table__, utc_now_naive())).where(ProspectRecord.id == p.id))
        fields["next_followup_at"] = None if met else p.next_followup_at
    return ProspectDetail(
        **fields,
        never_enrolled=never(p, a),
        their_timezone=their_zone(p, a),
        first_name=p.first_name,
        last_name=p.last_name,
        additional_phones=phones,
        status_reason=p.account_status_reason,
        instantly_status=p.instantly_status,
        outreach_lane=p.outreach_lane,
        enriched_at=p.enriched_at,
        updated_at=p.updated_at,
        provenance=provenance_of(p),
        conversation_starter=p.conversation_starter,
        personalization_notes=p.personalization_notes,
        talking_points=[str(point) for point in p.talking_points if point] if isinstance(p.talking_points, list) else [],
        notes=notes_of(p),
        version=p.version,
        persona_match=p.persona_match,
        why_this_person=p.why_this_person,
        evidence_url=p.evidence_url,
        rank=p.rank,
        role_verified_at=p.role_verified_at,
        prospected_at=p.prospected_at,
        do_not_contact_reason=p.do_not_contact_reason,
        email_source=p.email_source,
        phone_source=p.phone_source,
        location=prospecting.get("location"),
        left_company_suspected=prospecting.get("left_company_suspected") is True,
        email_other_company=prospecting.get("email_other_company"),
        history_outcome=p.history_outcome,
        touch_count=p.touch_count,
        last_channel=p.last_channel,
        last_touched_at=p.last_touched_at,
        past_companies=_past_companies(p),
        source_detail=p.source_detail,
        email_check=await email_views.for_person(session, p, a if account else None, utc_now_naive()),
        conflicts=conflicts_of(p),
    )
