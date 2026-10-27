"""Prospect queries: list, counts, options, the record and its history."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects import repo
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.repo import ProspectFilters
from gtm.modules.prospects.schemas import (
    AccountRef,
    PhoneNumber,
    ProspectDetail,
    ProspectListItem,
    ProspectNote,
    ProspectOptions,
    ProspectSort,
    ProspectSummary,
)
from gtm.modules.prospects.vocabulary import ENTITY
from gtm.platform import picklists
from gtm.platform.audit import history as audit_history
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.pagination import Page, PageParams
from gtm.platform.schemas import FieldSource, HistoryEntry, PersonRef

PROVENANCE_KEY = "_provenance"
# Owner slots are ids in the table; history shows the people's names instead.
_PERSON_FIELDS = ("assigned_to_id", "sdr_id")
# Bookkeeping the record already shows elsewhere, or that only mirrors another field.
_UNLISTED_FIELDS = {"enriched_at", "sdr_name", "assigned_rep_email", "sdr_assigned_at", "call_last_at", "linkedin_last_at"}


def _person(user: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=user.id, name=user.name) if user else None


def _host(value: str | None) -> str:
    return (value or "").strip().lower().removeprefix("www.")


def domain_mismatch(email: str | None, domain: str | None, aliases: list[str] | None) -> bool:
    """True when the prospect's email isn't on any of the account's domains."""
    if not email or "@" not in email or not domain:
        return False
    host = _host(email.rsplit("@", 1)[1])
    owned = {_host(domain), *(_host(alias) for alias in aliases or [])}
    return host not in owned and not any(host.endswith(f".{d}") for d in owned if d)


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


def _item_fields(p: ProspectRecord, account: AccountRef | None, owner, sdr, calls, touched, mismatch) -> dict[str, Any]:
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
        "status": p.account_status,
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
        "domain_mismatch": mismatch,
        "last_touch_at": touched,
        "next_followup_at": p.next_followup_at,
        "created_at": p.created_at,
    }


async def list_prospects(session: AsyncSession, filters: ProspectFilters, sort: ProspectSort, paging: PageParams):
    rows, total = await repo.list_page(session, filters, sort, paging.limit, paging.offset)
    items = []
    for p, name, domain, aliases, status, owner, sdr, calls, touched in rows:
        account = AccountRef(id=p.company_id, name=name, domain=domain, status=status) if p.company_id and name else None
        mismatch = domain_mismatch(p.email, domain, aliases) if account else False
        items.append(ProspectListItem(**_item_fields(p, account, owner, sdr, calls, touched, mismatch)))
    return Page(items=items, total=total, limit=paging.limit, offset=paging.offset)


async def summarize(session: AsyncSession, filters: ProspectFilters) -> ProspectSummary:
    return ProspectSummary(**await repo.summarize(session, filters))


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


async def ensure_can_edit(session: AsyncSession, actor: Actor, prospect_id: uuid.UUID) -> ProspectRecord:
    """Same rule as the legacy app: the prospect's AE or SDR, or an admin, may edit it."""
    prospect = await load(session, prospect_id)
    if not actor.is_admin and actor.user_id not in (prospect.assigned_to_id, prospect.sdr_id):
        raise Forbidden("Only the prospect's AE or SDR, or an admin, can edit this prospect.")
    return prospect


async def get_prospect(session: AsyncSession, prospect_id: uuid.UUID) -> ProspectDetail:
    owner, sdr = aliased(UserRecord), aliased(UserRecord)
    row = (
        await session.execute(
            select(ProspectRecord, AccountRecord, owner, sdr, repo.call_attempts(), repo.last_touch())
            .outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id)
            .outerjoin(owner, owner.id == ProspectRecord.assigned_to_id)
            .outerjoin(sdr, sdr.id == ProspectRecord.sdr_id)
            .where(ProspectRecord.id == prospect_id)
        )
    ).first()
    if row is None:
        raise NotFound("This prospect doesn't exist or was deleted.")
    p, a, owner_user, sdr_user, calls, touched = row
    account = None
    if a is not None and a.deleted_at is None:
        account = AccountRef(id=a.id, name=a.name, domain=a.domain, status=a.account_status)
    mismatch = domain_mismatch(p.email, a.domain, a.additional_domains) if account else False
    phones = [
        PhoneNumber(number=str(item.get("number")), label=item.get("label"))
        for item in (p.additional_phones or [])
        if isinstance(item, dict) and item.get("number")
    ]
    return ProspectDetail(
        **_item_fields(p, account, owner_user, sdr_user, calls, touched, mismatch),
        first_name=p.first_name,
        last_name=p.last_name,
        additional_phones=phones,
        status_reason=p.account_status_reason,
        instantly_status=p.instantly_status,
        outreach_lane=p.outreach_lane,
        marketing_channel=p.marketing_channel,
        enriched_at=p.enriched_at,
        updated_at=p.updated_at,
        provenance=provenance_of(p),
        conversation_starter=p.conversation_starter,
        personalization_notes=p.personalization_notes,
        talking_points=[str(point) for point in p.talking_points if point] if isinstance(p.talking_points, list) else [],
        notes=notes_of(p),
        version=p.version,
    )


async def get_history(session: AsyncSession, prospect_id: uuid.UUID, *, limit: int = 50) -> list[HistoryEntry]:
    rows = await audit_history(session, "contacts", prospect_id, limit=limit)
    people: set[uuid.UUID] = set()
    for row in rows:
        if row.actor_id:
            people.add(row.actor_id)
        for field in _PERSON_FIELDS:
            for side in ("from", "to"):
                value = ((row.changes or {}).get(field) or {}).get(side)
                if value:
                    people.add(uuid.UUID(str(value)))
    names = {u.id: u for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_(people)))} if people else {}

    entries = []
    for row in rows:
        actor = _person(names.get(row.actor_id)) if row.actor_id else None
        if row.action != "update":
            kind = "created" if row.action == "insert" else "deleted"
            entries.append(HistoryEntry(occurred_at=row.occurred_at, actor=actor, kind=kind))
            continue
        changes = {k: v for k, v in (row.changes or {}).items() if k not in _UNLISTED_FIELDS}
        for field in _PERSON_FIELDS:
            if field in changes:
                changes[field] = {
                    side: (names[uuid.UUID(str(v))].name if v and uuid.UUID(str(v)) in names else None)
                    for side, v in changes[field].items()
                }
        if not changes:
            continue
        if "account_status" in changes:
            reason = (changes.pop("account_status_reason", None) or {}).get("to")
            status = {"account_status": changes.pop("account_status")}
            entries.append(HistoryEntry(occurred_at=row.occurred_at, actor=actor, kind="status", changes=status, reason=reason))
            if not changes:
                continue
        entries.append(HistoryEntry(occurred_at=row.occurred_at, actor=actor, kind="changed", changes=changes))
    return entries
