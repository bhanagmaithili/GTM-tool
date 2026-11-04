"""Annie's side of prospecting (spec 20.6): who was found, approving or rejecting them, and adding someone by hand."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospect_runs import planning, queueing, readiness
from gtm.modules.prospect_runs.payload import is_suppressed
from gtm.modules.prospect_runs.schemas import AccountContacts, BacklogContact, ContactConflict, ContactReview, FindStarted
from gtm.modules.prospect_runs.vocabulary import CONFLICTS_KEY, REJECT_SUPPRESS_DAYS, SENDABLE_GRADES, STUDIO_SOURCE
from gtm.modules.prospects.commands import mark_provenance, normalize_linkedin
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.rules import UNSENDABLE_EMAIL_STATUSES
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.watchtower.matching import person_key
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable

_p = ProspectRecord
_ORDER = {"pending_review": 0, "ready": 1, None: 2, "rejected": 3, "suppressed": 4}
_TRAILING_ID = re.compile(r"(-[0-9a-f]{6,}|-\d+)$")


def sendable(contact: ProspectRecord) -> bool:
    good = contact.email_grade is None or contact.email_grade in SENDABLE_GRADES
    return good and contact.email_status not in UNSENDABLE_EMAIL_STATUSES and not contact.do_not_contact


def _view(contact: ProspectRecord) -> BacklogContact:
    data = contact.enrichment_data if isinstance(contact.enrichment_data, dict) else {}
    raw = data.get(CONFLICTS_KEY)
    conflicts = [ContactConflict(field=name, ours=_shown(entry.get("ours")), studio=_shown(entry.get("studio"))) for name, entry in raw.items() if isinstance(entry, dict)] if isinstance(raw, dict) else []
    return BacklogContact(
        id=contact.id, name=contact.name, title=contact.title, email=contact.email, email_grade=contact.email_grade, email_status=contact.email_status, email_sendable=sendable(contact), phone=contact.phone, phone_type=contact.phone_type,
        phone_status=contact.phone_status, linkedin_url=contact.linkedin_url, timezone=contact.timezone, buying_role=contact.buying_role, persona_match=contact.persona_match, prospect_status=contact.prospect_status, rank=contact.rank,
        why_this_person=contact.why_this_person, evidence_url=contact.evidence_url, role_verified_at=contact.role_verified_at, do_not_contact=contact.do_not_contact, conflicts=conflicts,
    )  # fmt: skip


def _shown(value: object) -> str | None:
    return None if value is None else str(value)


async def _row(session: AsyncSession, allowed: set[str], account_id: uuid.UUID) -> SourcingAccountRecord:
    row = await session.get(SourcingAccountRecord, account_id)
    if row is None or row.is_test:
        raise NotFound("That account doesn't exist.")
    if row.section not in allowed:
        raise Forbidden("This sourcing section isn't part of your role.")
    return row


async def contacts_of(session: AsyncSession, allowed: set[str], account_id: uuid.UUID) -> AccountContacts:
    row = await _row(session, allowed, account_id)
    company = await session.get(AccountRecord, row.company_id) if row.company_id else None
    if company is None:
        return AccountContacts(state="waiting", error=None, ready=0, pending=0, thin=False, missing=[], notes=None, prospected_at=None, contacts=[])
    people = (await session.scalars(select(_p).where(_p.company_id == company.id))).all()
    state = (await readiness.for_companies(session, [company.id]))[company.id]
    ordered = sorted(people, key=lambda person: (_ORDER.get(person.prospect_status, 2), person.rank if person.rank is not None else 999, person.name.lower()))
    return AccountContacts(
        state=company.prospect_state or "waiting", error=company.prospect_error, ready=state.ready, pending=state.pending, thin=bool(company.prospected_at) and not state.complete, missing=state.missing, notes=company.prospect_notes,  # type: ignore[arg-type]
        prospected_at=company.prospected_at, contacts=[_view(person) for person in ordered],
    )  # fmt: skip


async def _contact_at(session: AsyncSession, row: SourcingAccountRecord, contact_id: uuid.UUID) -> ProspectRecord:
    contact = await session.get(_p, contact_id)
    if contact is None or row.company_id is None or contact.company_id != row.company_id:
        raise NotFound("That contact isn't on this account.")
    return contact


async def review_contact(session: AsyncSession, actor: Actor, allowed: set[str], account_id: uuid.UUID, contact_id: uuid.UUID, body: ContactReview, now: datetime) -> AccountContacts:
    row = await _row(session, allowed, account_id)
    contact = await _contact_at(session, row, contact_id)
    if contact.do_not_contact:
        raise Conflict("This person asked not to be contacted, so they stay out.")
    await bind_actor(session, actor.user_id)
    if body.decision == "approve":
        contact.prospect_status, contact.prospect_suppressed_until, contact.rejected_reason = "ready", None, None
    elif body.decision == "reject":
        contact.prospect_status, contact.prospect_suppressed_until = "rejected", now.date() + timedelta(days=REJECT_SUPPRESS_DAYS)
        contact.rejected_reason = " ".join((body.reason or "").split())[:2000] or None
    if body.buying_role:
        contact.buying_role = body.buying_role
        mark_provenance(contact, ["buying_role"], "manual", by=actor.user_id)
    contact.updated_at = now
    await session.commit()
    return await contacts_of(session, allowed, account_id)


def _names_from(key: str) -> tuple[str, str]:
    """Something to call them until Studio finds their real name: "jane-doe-12" is Jane Doe."""
    words = _TRAILING_ID.sub("", key.removeprefix("/in/")).replace("_", "-").split("-")
    first, *rest = [word.capitalize() for word in words if word] or ["New"]
    return first, " ".join(rest)


async def add_by_linkedin(session: AsyncSession, actor: Actor, allowed: set[str], account_id: uuid.UUID, url: str, now: datetime) -> AccountContacts:
    row = await _row(session, allowed, account_id)
    normalized = normalize_linkedin(url)
    key = person_key(normalized)
    if not key or not key.startswith("/in/"):
        raise Unprocessable("Paste a linkedin.com/in/ profile address.")
    if row.company_id is None:
        await planning.apply_companies(session, actor, [row])
    company_id = row.company_id
    if company_id is None:
        raise Conflict("This account has no company yet.")
    found = next((person for person in (await session.scalars(select(_p).where(func.lower(_p.linkedin_url).contains(key, autoescape=True)).limit(20))).all() if person_key(person.linkedin_url) == key), None)
    if found is not None and found.company_id != company_id:
        raise Conflict("That person is already in the CRM at another account.")
    if found is not None and is_suppressed(found, now.date()):
        raise Conflict("That person asked not to be contacted, or was rejected in the last 180 days.")
    await bind_actor(session, actor.user_id)
    contact = found
    if contact is None:
        first, last = _names_from(key)
        contact = _p(
            id=uuid.uuid4(), company_id=company_id, first_name=first, last_name=last, linkedin_url=normalized, events=[], email_open_count=0, email_click_count=0, enrichment_data={"source": "manual_prospect", "added_via": "backlog_review", "uploaded_by": actor.email},
            created_at=now, updated_at=now, version=1, do_not_contact=False, email_status="unknown", phone_status="unknown",
        )  # fmt: skip
        session.add(contact)
        # Only the address came from a person. The name's a guess, for Studio to replace.
        mark_provenance(contact, ["first_name", "last_name"], STUDIO_SOURCE)
        mark_provenance(contact, ["linkedin_url"], "manual", by=actor.user_id)
    contact.prospect_status, contact.prospect_suppressed_until = "ready", None
    await session.flush()
    slot = await queueing.usable_slot(session, "fix_contact")
    if slot is not None:
        await queueing.queue_run(session, slot, company_id, "fix_contact", now, section=row.section, contact_id=contact.id, started_by=actor.user_id)
    await session.commit()
    return await contacts_of(session, allowed, account_id)


async def find_again(session: AsyncSession, actor: Actor, allowed: set[str], account_id: uuid.UUID, now: datetime) -> FindStarted:
    row = await _row(session, allowed, account_id)
    slot = await queueing.usable_slot(session)
    if slot is None:
        raise Conflict("The prospecting slot is switched off or has no webhook. An admin can set it in Settings → Agents & Workflows.")
    if row.company_id is None:
        await planning.apply_companies(session, actor, [row])
    company = await session.get(AccountRecord, row.company_id) if row.company_id else None
    if company is None:
        raise Conflict("This account has no company yet.")
    run = await queueing.queue_run(session, slot, company.id, "reverify" if company.prospected_at else "new", now, section=row.section, started_by=actor.user_id)
    row.prospect_requested_at = row.prospect_requested_at or now
    await session.commit()
    return FindStarted(queued=run is not None, detail="Finding contacts. It starts within a minute." if run else "Someone's already finding this account's contacts.")
