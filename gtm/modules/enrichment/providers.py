"""One provider order per contact field, and the Apollo step that every enrich and re-enrich path shares.

MoltSets runs inside Studio's agents (the Contact Fixer and prospecting), so "MoltSets first" means a Studio run, and Apollo is what the CRM calls itself: after
the Studio run when it found nothing or failed, and straight away when Studio can't be asked. Phone comes from Apollo only. FullEnrich is not in any order.
Apollo is not limited here (Rakesh, 10 Nov): what it spends is recorded for him to read, and a person is only looked up again after RECHECK.
"""
from __future__ import annotations

import dataclasses
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.enrichment.models import EnrichmentSettingsRecord, ProviderCallRecord
from gtm.modules.prospecting.people_sources import ApolloPeople, PeopleSource
from gtm.modules.prospecting.sources import ProviderUnavailable
from gtm.modules.prospects import commands
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable

FIELDS = ("phone", "email", "linkedin_url")
PROVIDERS = ("moltsets", "apollo")
DEFAULT_ORDER: dict[str, list[str]] = {"phone": ["apollo"], "email": ["moltsets", "apollo"], "linkedin_url": ["moltsets", "apollo"]}
# Apollo's own prices as read from the account on 10 Nov: 1 credit a net-new verified email, 5 a verified phone. Estimates, as the API doesn't report what a call cost.
CREDITS = {"email": 1, "phone": 5, "linkedin_url": 0}
# A person Apollo has already been asked about isn't asked again for this long, so a field it can't find doesn't cost a credit on every run.
RECHECK = timedelta(days=30)
APOLLO_ONLY_FIELDS = {"phone"}


async def load_order(session: AsyncSession) -> dict[str, list[str]]:
    row = await session.get(EnrichmentSettingsRecord, 1)
    stored = row.provider_order if row is not None and isinstance(row.provider_order, dict) else {}
    return {field: [name for name in stored.get(field, DEFAULT_ORDER[field]) if name in PROVIDERS] or list(DEFAULT_ORDER[field]) for field in FIELDS}


async def save_order(session: AsyncSession, order: dict[str, list[str]], by: uuid.UUID | None, now: datetime) -> dict[str, list[str]]:
    clean: dict[str, list[str]] = {}
    for field in FIELDS:
        names = order.get(field)
        if not isinstance(names, list) or not names or any(name not in PROVIDERS for name in names) or len(set(names)) != len(names):
            raise Unprocessable(f"{field} needs one or two of {', '.join(PROVIDERS)}, each once.")
        if field in APOLLO_ONLY_FIELDS and names != ["apollo"]:
            raise Unprocessable("Phone numbers come from Apollo only: MoltSets' phone plan isn't used.")
        clean[field] = names
    row = await session.get(EnrichmentSettingsRecord, 1)
    if row is None:
        row = EnrichmentSettingsRecord(id=1)
        session.add(row)
    row.provider_order, row.updated_at, row.updated_by_id = clean, now, by
    await session.flush()
    return clean


def apollo_may_fill(order: dict[str, list[str]], field: str) -> bool:
    return "apollo" in order.get(field, [])


def moltsets_first(order: dict[str, list[str]], field: str) -> bool:
    return order.get(field, [None])[0] == "moltsets"


def blank_fields(contact: Any) -> set[str]:
    """What a lookup would fill for this person: an email (or a bounced one) and a LinkedIn address. A phone is asked for by a click only."""
    missing = set()
    if not (contact.email or "").strip() or contact.email_status == "bounced":
        missing.add("email")
    if not (contact.linkedin_url or "").strip():
        missing.add("linkedin_url")
    return missing


def _restrict(facts: commands.PersonFacts, fields: set[str]) -> commands.PersonFacts:
    keep = {"provider_id": facts.provider_id}
    for field in fields:
        keep[field] = getattr(facts, field)
        if field == "email":
            keep["email_verified"] = facts.email_verified
    return dataclasses.replace(commands.PersonFacts(), **keep)


async def _asked_recently(session: AsyncSession, contact_id: uuid.UUID, field: str, now: datetime) -> bool:
    found = await session.scalar(
        select(ProviderCallRecord.id).where(
            ProviderCallRecord.contact_id == contact_id, ProviderCallRecord.provider == "apollo", ProviderCallRecord.field == field,
            ProviderCallRecord.outcome.in_(("found", "none")), ProviderCallRecord.at >= now - RECHECK,
        ).limit(1)
    )  # fmt: skip
    return found is not None


def record(session: AsyncSession, provider: str, field: str, contact_id: uuid.UUID | None, outcome: str, now: datetime, *, run_id: uuid.UUID | None = None, credits: int = 0, reason: str | None = None, by: uuid.UUID | None = None, estimated: bool = True) -> None:
    session.add(ProviderCallRecord(id=uuid.uuid4(), at=now, provider=provider, field=field, contact_id=contact_id, run_id=run_id, outcome=outcome, credits=credits, estimated=estimated, reason=reason, triggered_by_id=by))


async def apollo_fill(session: AsyncSession, contact_id: uuid.UUID, fields: set[str], now: datetime, *, run_id: uuid.UUID | None = None, by: uuid.UUID | None = None, reason: str | None = None, force: bool = False, rest: bool = False, source: PeopleSource | None = None) -> list[str]:
    """Ask Apollo for these fields of one person and write what it returns by the usual rule: blanks filled, a person's own edit never overwritten.

    ``rest`` also lets Apollo refresh the person's title, seniority and zone (a rep's own re-enrich click). Returns the fields that changed; never raises for a provider error.
    """
    asked = {field for field in fields if force or not await _asked_recently(session, contact_id, field, now)}
    if not asked and not rest:
        return []
    key = get_settings().apollo_api_key
    source = source or (ApolloPeople(key) if key else None)
    contact = await session.get(ProspectRecord, contact_id)
    if source is None or contact is None:
        for field in sorted(asked):
            record(session, "apollo", field, contact_id, "error", now, run_id=run_id, reason="Apollo isn't connected." if source is None else "The person is gone.", by=by)
        return []
    name = source.name
    from gtm.modules.accounts.models import AccountRecord
    from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX

    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    domain = account.domain if account is not None and not account.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX) else None
    try:
        facts = await source.enrich_person(first_name=contact.first_name, last_name=contact.last_name, domain=domain, email=contact.email, linkedin_url=contact.linkedin_url)
    except ProviderUnavailable as error:
        for field in sorted(asked):
            record(session, name, field, contact_id, "error", now, run_id=run_id, reason=str(error)[:300], by=by)
        return []
    if facts is None:
        for field in sorted(asked):
            record(session, name, field, contact_id, "none", now, run_id=run_id, reason=reason, by=by)
        return []
    allowed = asked | ({"title", "seniority", "timezone"} if rest else set())
    changed = await commands.apply_enrichment(session, contact_id, _restrict(facts, allowed), source=name, raw={"provider_id": facts.provider_id} if facts.provider_id else {})
    for field in sorted(asked):
        got = bool(getattr(facts, field))
        record(session, name, field, contact_id, "found" if got else "none", now, run_id=run_id, credits=CREDITS[field] if got else 0, reason=reason, by=by)
    return changed
