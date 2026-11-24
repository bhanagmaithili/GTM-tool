"""Prospect commands: edits in place, adding prospects, and applying enrichment.

Edits keep the legacy side effects that matter: a new title or seniority
re-runs the persona, and a new phone re-infers the time zone unless one was set
by hand. Owners and status still go through the legacy endpoints, which hand
off sequences and write the status note.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any
from zoneinfo import available_timezones

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import titles
from gtm.modules.outreach import system_tasks
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.persona import classify_persona
from gtm.modules.prospects.schemas import ProspectDetail, ProspectPatch
from gtm.modules.prospects.service import PROVENANCE_KEY, get_prospect, load, provenance_of
from gtm.modules.prospects import zone_trust
from gtm.modules.prospects.timezones import infer_timezone_with_source, location_of
from gtm.modules.prospects.vocabulary import new_number_key
from gtm.modules.sequences import phone_steps
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# A person's profile, as a rep types it on the prospect page; other paths keep the looser check (Sales Navigator links).
_PROFILE = re.compile(r"linkedin\.com/in/[^/?#\s]+", re.IGNORECASE)
_LINKEDIN = re.compile(r"^(https?://)?([a-z0-9-]+\.)*linkedin\.com/\S+$", re.IGNORECASE)
# Fields whose source (manual, a provider) the record page shows.
TRACKED = ("first_name", "last_name", "title", "seniority", "email", "phone", "linkedin_url", "timezone")
# Enrichment fills these when empty, or refreshes values a provider set before.
ENRICHABLE = ("email", "phone", "title", "seniority", "linkedin_url", "timezone")
# A guess from someone's title: prospecting's answer replaces it, as it does any lookup's.
TITLE_RULE = "title_rule"
ENRICHMENT_SOURCES = frozenset({"apollo", "crustdata", "demo", "hunter", "prospeo", "studio", TITLE_RULE})


def is_email(value: str) -> bool:
    return bool(_EMAIL.match(value))


def mark_provenance(p: ProspectRecord, fields: list[str], source: str, by: uuid.UUID | None = None) -> None:
    data = dict(p.enrichment_data or {})
    marks = dict(data.get(PROVENANCE_KEY) or {})
    at = utc_now_naive().isoformat() + "Z"
    for name in fields:
        marks[name] = {"source": source, "at": at, **({"by": str(by)} if by else {})}
    data[PROVENANCE_KEY] = marks
    p.enrichment_data = data


def normalize_linkedin(url: str | None) -> str | None:
    value = (url or "").strip()
    if not value:
        return None
    if not _LINKEDIN.match(value):
        raise Unprocessable("Enter a linkedin.com profile address.")
    return value if value.lower().startswith(("http://", "https://")) else f"https://{value}"


def same_linkedin(one: str | None, other: str | None) -> bool:
    """The same profile, however the address is written: http or https, www or a country prefix, a trailing slash, a query."""
    def key(value: str | None) -> str:
        text = re.sub(r"^https?://", "", (value or "").strip().lower())
        text = re.sub(r"^(www\.|[a-z]{2}\.)", "", text)
        return text.split("?", 1)[0].split("#", 1)[0].rstrip("/")

    return bool(key(one)) and key(one) == key(other)


def phone_kind(type_cd: str | None) -> str | None:
    """Apollo's number type as ours: mobile, direct or hq."""
    kind = str(type_cd or "").lower()
    return "mobile" if "mobile" in kind else "direct" if "direct" in kind else "hq" if "hq" in kind else None


async def email_taken(session: AsyncSession, email: str, *, except_id: uuid.UUID | None = None) -> bool:
    stmt = select(ProspectRecord.id).where(func.lower(ProspectRecord.email) == email.strip().lower())
    if except_id:
        stmt = stmt.where(ProspectRecord.id != except_id)
    return (await session.scalar(stmt.limit(1))) is not None


def refresh_derived(p: ProspectRecord, account: AccountRecord | None, changed: set[str], explicit_timezone: bool) -> None:
    """Re-derive what follows from the record: persona and time zone as the legacy update does, a role the title says, and whether the phone is known wrong."""
    if changed & {"title", "seniority"}:
        p.persona = classify_persona(p.title, p.seniority)
    # Nobody should have to pick a role the title already says.
    if (p.title or "").strip() and not (p.buying_role or "").strip() and "buying_role" not in changed:
        match, role = titles.read(p.title)
        p.buying_role, p.persona_match = role, p.persona_match or match
        mark_provenance(p, ["buying_role", "persona_match"], TITLE_RULE)
    # A new number hasn't been shown to be wrong.
    if "phone" in changed:
        p.phone_status = "unknown"
    # Spec 53.6: a zone someone set stays; a new number re-infers only what was a guess.
    if not explicit_timezone and (("phone" in changed and zone_trust.source_of(p) != zone_trust.VERIFIED) or not p.timezone or zone_trust.source_of(p) == zone_trust.FALLBACK):
        inferred, source = infer_timezone_with_source(
            phone=p.phone,
            contact_location=location_of(p),
            company_hq=account.headquarters if account else None,
            company_region=account.region if account else None,
            company_name=account.name if account else None,
        )
        if inferred and not (source == zone_trust.FALLBACK and p.timezone and zone_trust.source_of(p) in zone_trust.TRUSTED):
            p.timezone, p.timezone_source = inferred, source


async def _clean(session: AsyncSession, prospect_id: uuid.UUID, data: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for field, value in data.items():
        if field == "additional_phones":
            cleaned[field] = [
                {"number": phone["number"].strip(), "label": (phone.get("label") or "").strip() or None}
                for phone in value or []
                if (phone.get("number") or "").strip()
            ] or None
            continue
        text = (value or "").strip() if isinstance(value, str) or value is None else value
        if field == "first_name" and not text:
            raise Unprocessable("A prospect needs a first name.")
        if field == "email" and text:
            if not _EMAIL.match(text):
                raise Unprocessable("That doesn't look like an email address.")
            if await email_taken(session, text, except_id=prospect_id):
                raise Unprocessable("Another prospect already has this email.")
        if field == "linkedin_url":
            text = normalize_linkedin(text)
            if text and not _PROFILE.search(text):
                raise Unprocessable("Enter a linkedin.com/in/ profile link.")
        if field == "timezone" and text and text not in available_timezones():
            raise Unprocessable("Choose a time zone from the list.")
        cleaned[field] = "" if field == "last_name" and not text else (text or None)
    return cleaned


async def update_prospect(session: AsyncSession, actor: Actor, prospect_id: uuid.UUID, patch: ProspectPatch) -> ProspectDetail:
    p = await load(session, prospect_id, lock=True)
    if patch.version != p.version:
        raise Conflict("Someone else changed this prospect since you opened it.", current_version=p.version)
    cleaned = await _clean(session, prospect_id, patch.model_dump(exclude_unset=True, exclude={"version"}))
    changed = {field for field, value in cleaned.items() if getattr(p, field) != value}
    if not changed:
        return await get_prospect(session, prospect_id)

    account = await session.get(AccountRecord, p.company_id) if p.company_id else None
    await bind_actor(session, actor.user_id)
    # One UPDATE per save, so the version moves by one and history shows one entry.
    with session.no_autoflush:
        for field in changed:
            setattr(p, field, cleaned[field])
        if "timezone" in changed:
            # Set by hand: verified, and no repair or new number changes it (53.6).
            p.timezone_source = zone_trust.VERIFIED if p.timezone else None
        if "email" in changed:
            # A new address hasn't bounced: the mark was the old one's.
            p.email_verified = False
            if (p.email_status or "").lower() == "bounced":
                p.email_status = "unknown"
        refresh_derived(p, account, changed, explicit_timezone="timezone" in cleaned)
        mark_provenance(p, sorted(changed & set(TRACKED)), "manual", actor.user_id)
        p.updated_at = utc_now_naive()
    if "phone" in changed:
        await system_tasks.close(session, now=utc_now_naive(), status="completed", system_key=new_number_key(p.id))
        await session.flush()
        await phone_steps.number_found(session, p.id, utc_now_naive())  # a call step skipped for want of a number comes back (R3.3)
    await session.commit()
    await session.refresh(p)
    return await get_prospect(session, prospect_id)


@dataclass(frozen=True)
class PersonFacts:
    """What a provider knows about a person; any field may be missing."""

    first_name: str | None = None
    last_name: str | None = None
    title: str | None = None
    seniority: str | None = None
    email: str | None = None
    email_verified: bool = False
    phone: str | None = None
    phone_type: str | None = None  # mobile, direct or hq, when the provider says
    linkedin_url: str | None = None
    timezone: str | None = None
    provider_id: str | None = None


async def apply_enrichment(session: AsyncSession, prospect_id: uuid.UUID, facts: PersonFacts, *, source: str, raw: dict[str, Any]) -> list[str]:
    """Fill blanks, or refresh what a provider set before; never overwrite a person's edit."""
    p = await load(session, prospect_id, lock=True)
    account = await session.get(AccountRecord, p.company_id) if p.company_id else None
    marks = provenance_of(p)
    taken = bool(facts.email) and await email_taken(session, facts.email, except_id=p.id)
    updated: list[str] = []
    for field in ENRICHABLE:
        value = getattr(facts, field)
        if field == "linkedin_url" and value:
            try:
                value = normalize_linkedin(value)
            except Unprocessable:
                value = None
        if value in (None, ""):
            continue
        current = getattr(p, field)
        mark = marks.get(field)
        if current not in (None, "") and (mark is None or mark.source not in ENRICHMENT_SOURCES):
            continue
        if field == "linkedin_url" and current and same_linkedin(current, value):
            continue  # the same profile written another way: nothing to change
        if field == "email" and taken:
            continue
        if current != value:
            setattr(p, field, value)
            updated.append(field)
            if field == "timezone":
                # A provider's zone, with no city to confirm it: inferred (53.6, F).
                p.timezone_source = zone_trust.INFERRED
    if "email" in updated or (facts.email and facts.email == p.email):
        p.email_verified = facts.email_verified
    refresh_derived(p, account, set(updated), explicit_timezone="timezone" in updated)
    mark_provenance(p, updated, source)
    if "phone" in updated:
        await system_tasks.close(session, now=utc_now_naive(), status="completed", system_key=new_number_key(p.id))
        await session.flush()
        await phone_steps.number_found(session, p.id, utc_now_naive())  # a call step skipped for want of a number comes back (R3.3)
    data = dict(p.enrichment_data or {})
    providers = dict(data.get("providers") or {})
    providers[source] = {**raw, "fetched_at": utc_now_naive().isoformat() + "Z"}
    data["providers"] = providers
    if facts.provider_id:
        data["provider_ids"] = {**(data.get("provider_ids") or {}), source: facts.provider_id}
    p.enrichment_data = data
    p.enriched_at = utc_now_naive()
    p.updated_at = utc_now_naive()
    return updated


async def create_prospects(
    session: AsyncSession, actor: Actor, account: AccountRecord, people: list[PersonFacts], *, source: str
) -> tuple[list[uuid.UUID], int]:
    """Add found people to an account; anyone already there (same provider id or email) is skipped.

    Owners follow the account, as in the legacy add-prospect form; with no account
    owner, a rep who isn't an admin takes the prospect in their own slot.
    """
    key = ProspectRecord.enrichment_data["provider_ids"][source].astext
    known = set(await session.scalars(select(key).where(ProspectRecord.company_id == account.id, key.is_not(None))))
    ae_id, sdr_id = account.assigned_to_id, account.sdr_id
    if not ae_id and not sdr_id and not actor.is_admin:
        if actor.role == "sdr":
            sdr_id = actor.user_id
        else:
            ae_id = actor.user_id
    owners = {u.id: u for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_([i for i in (ae_id, sdr_id) if i])))}

    await bind_actor(session, actor.user_id)
    now = utc_now_naive()
    created: list[uuid.UUID] = []
    skipped = 0
    for person in people:
        first = (person.first_name or "").strip()
        if not first or (person.provider_id and person.provider_id in known):
            skipped += 1
            continue
        email = (person.email or "").strip() or None
        if email and (not _EMAIL.match(email) or await email_taken(session, email)):
            email = None
        try:
            linkedin = normalize_linkedin(person.linkedin_url)
        except Unprocessable:
            linkedin = None
        p = ProspectRecord(
            id=uuid.uuid4(),
            company_id=account.id,
            first_name=first,
            last_name=(person.last_name or "").strip(),
            title=(person.title or "").strip() or None,
            seniority=person.seniority,
            email=email,
            email_verified=bool(email and person.email_verified),
            phone=(person.phone or "").strip() or None,
            linkedin_url=linkedin,
            timezone=person.timezone if person.timezone in available_timezones() else None,
            timezone_source=zone_trust.INFERRED if person.timezone in available_timezones() else None,
            events=[],
            email_open_count=0,
            email_click_count=0,
            assigned_to_id=ae_id,
            assigned_rep_email=owners[ae_id].email if ae_id in owners else None,
            sdr_id=sdr_id,
            sdr_name=owners[sdr_id].name if sdr_id in owners else None,
            sdr_assigned_at=now if sdr_id else None,
            enrichment_data={
                "source": "manual_prospect",
                "added_via": "people_search",
                "uploaded_by": actor.email,
                "uploaded_at": now.isoformat(),
                "provider_ids": {source: person.provider_id} if person.provider_id else {},
            },
            enriched_at=now,
            created_at=now,
            updated_at=now,
            version=1,
        )
        p.persona = classify_persona(p.title, p.seniority)
        refresh_derived(p, account, set(), explicit_timezone=bool(p.timezone))
        mark_provenance(p, [field for field in ENRICHABLE if getattr(p, field)], source)
        session.add(p)
        created.append(p.id)
        if person.provider_id:
            known.add(person.provider_id)
    await session.commit()
    return created, skipped
