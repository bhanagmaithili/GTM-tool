"""Crustdata, the third step of the contact chain: MoltSets (Studio) first, Apollo second, and what both left blank is asked of Crustdata.

It follows the Apollo step's rules (providers.apollo_fill): blanks are filled, a person's own edit is never overwritten, an answer for someone else is dropped by the identity guard, a role address
is never written, and a person already asked is not asked again for RECHECK days. Every call is a row in the provider log (credits rounded UP to whole credits: the log holds whole numbers, the account's balance is read live).
Three things stop it without an error to chase: the switch (``crustdata_fill_on``, off by default), the daily cap (credits in any rolling 24 hours, 0 = none) and a per-run ceiling; a 402 stops it for an hour.
The key is the one saved on Settings > Integrations. It is read whether or not that card's own switch is on: the card's switch governs a daily read (there is none), this one governs spending.
"""
from __future__ import annotations

import hashlib
import math
import time
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.crustdata import CrustdataClient, CrustdataError
from gtm.modules.enrichment import identity, providers
from gtm.modules.enrichment.models import ProviderCallRecord
from gtm.modules.prospecting.crustdata_people import CrustdataPeople
from gtm.modules.prospecting.sources import ProviderUnavailable
from gtm.modules.prospects import commands
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.tool_sync import service as tool_service

PROVIDER = "crustdata"
RUN_CEILING = 300  # credits one Studio run's people may use before the rest wait for a person to look
STOP_AFTER_402 = timedelta(hours=1)
FIELDS = providers.FIELDS


async def saved_key(session: AsyncSession) -> str | None:
    row = await tool_service.peek(session, PROVIDER)
    return tool_service._secrets(row).get("api_key") or None


_ACCESS_TTL = 600.0
_ACCESS: dict[str, tuple[float, bool]] = {}  # a short hash of the key (never the key) -> (when read, contact enrich allowed)


async def contact_allowed(client: CrustdataClient, key: str) -> bool:
    """Whether this key may call the contact endpoint (emails and phones), from its own /account/endpoints (free), kept for ten minutes. Unreadable means NOT allowed: a contact call is never made on a guess."""
    tag = hashlib.sha256(key.encode()).hexdigest()[:12]
    cached = _ACCESS.get(tag)
    if cached is not None and time.monotonic() - cached[0] < _ACCESS_TTL:
        return cached[1]
    try:
        entries = ((await client.account_endpoints(path="/person/contact/enrich")).data or {}).get("endpoints") or []
    except CrustdataError:
        return False
    allowed = any(isinstance(e, dict) and e.get("path") == "/person/contact/enrich" and e.get("status") == "enabled" for e in entries)
    _ACCESS[tag] = (time.monotonic(), allowed)
    return allowed


async def source_for(session: AsyncSession) -> CrustdataPeople | None:
    key = await saved_key(session)
    if not key:
        return None
    client = CrustdataClient(key)
    source = CrustdataPeople(client)
    if not await contact_allowed(client, key):
        source.denied.add("contact")  # this key has no emails or phones: they are never asked for
    return source


async def credits_since(session: AsyncSession, since: datetime, *, run_id: uuid.UUID | None = None) -> int:
    query = select(func.coalesce(func.sum(ProviderCallRecord.credits), 0)).where(ProviderCallRecord.provider == PROVIDER, ProviderCallRecord.at >= since)
    if run_id is not None:
        query = query.where(ProviderCallRecord.run_id == run_id)
    return int(await session.scalar(query) or 0)


async def stop_reason(session: AsyncSession, now: datetime, run_id: uuid.UUID | None = None) -> str | None:
    """Why Crustdata isn't asked right now, in plain words, or None."""
    broke = await session.scalar(select(ProviderCallRecord.id).where(ProviderCallRecord.provider == PROVIDER, ProviderCallRecord.outcome == "out_of_credits", ProviderCallRecord.at >= now - STOP_AFTER_402).limit(1))
    if broke is not None:
        return "Crustdata said the account is out of credits, so it isn't asked again for an hour."
    cap = (await providers.load_settings(session)).crustdata_daily_cap
    if cap and await credits_since(session, now - timedelta(hours=24)) >= cap:
        return f"The Crustdata daily cap of {cap} credits was reached."
    if run_id is not None and await credits_since(session, now - timedelta(days=2), run_id=run_id) >= RUN_CEILING:
        return f"This run has already used {RUN_CEILING} Crustdata credits."
    return None


def _log(session: AsyncSession, fields: list[str], contact_id: uuid.UUID, outcomes: dict[str, tuple[str, str | None]], now: datetime, run_id: uuid.UUID | None, by: uuid.UUID | None, spent: float) -> None:
    """One row a field; the whole call's credits (rounded up) ride on the first row so the log adds up to what was spent."""
    whole = math.ceil(spent - 1e-9) if spent > 0 else 0
    for index, field in enumerate(fields):
        outcome, why = outcomes[field]
        providers.record(session, PROVIDER, field, contact_id, outcome, now, run_id=run_id, credits=whole if index == 0 else 0, reason=why, by=by, estimated=False)


async def email_verdict(session: AsyncSession, contact: ProspectRecord, account: Any, facts: Any, level: str) -> tuple[bool, tuple[str, str] | None, list[str]]:
    """The rules for an email a provider gave: (usable, why not as an (outcome, reason), flags to review). A role address (info@, sales@) is never written; with only a weak name match it must be at the account's own domain;
    the address that bounced is not written again, and a different one replaces it (the old one is kept in the person's data). A sister company's domain is written and flagged."""
    at_account = providers._email_at_account(facts.email, account)
    kind = identity.email_kind(facts.email, (contact.first_name, contact.last_name), (facts.first_name, facts.last_name))
    if kind == "role":
        return False, ("mismatch", "A role address (info@, sales@ and the like) is never written"), []
    if level == identity.WEAK and not at_account:
        return False, ("mismatch", f"Only a weak name match, and the email is at {facts.email.rsplit('@', 1)[-1]}, not the account's domain"[:200]), []
    flags = (["other-domain"] if not at_account else []) + (["unusual-address"] if kind == "unusual" else [])
    if contact.email and contact.email_status == "bounced":
        if facts.email.strip().lower() == contact.email.strip().lower():
            return False, ("none", "The same address as the one that bounced"), flags
        data = dict(contact.enrichment_data or {})
        contact.enrichment_data = {**data, "previous_emails": [*(data.get("previous_emails") or []), contact.email]}
        contact.email, contact.email_status, contact.email_verified = None, "unknown", False
        await session.flush()
    return True, None, flags


async def crustdata_fill(session: AsyncSession, contact_id: uuid.UUID, fields: set[str], now: datetime, *, run_id: uuid.UUID | None = None, by: uuid.UUID | None = None, reason: str | None = None, force: bool = False, source: CrustdataPeople | None = None) -> list[str]:
    """Ask Crustdata for these fields of one person and write what comes back by the usual rule. Returns the fields that changed; never raises for a provider error."""
    contact = await session.get(ProspectRecord, contact_id)
    source = source or await source_for(session)
    if source is not None and "contact" in source.denied:
        fields = set(fields) - {"email", "phone"}  # this key has no emails or phones: never asked, and no "asked and found nothing" row that would hold back a later key for 30 days
    asked = []
    for field in sorted(fields):
        if field in FIELDS and (force or not await providers.asked_recently(session, contact_id, field, now, PROVIDER)):
            asked.append(field)
    if not asked:
        return []
    stopped = await stop_reason(session, now, run_id)
    if contact is None or source is None or stopped:
        why = "The person is gone." if contact is None else stopped or "Crustdata isn't connected: no API key is saved."
        _log(session, asked, contact_id, {f: ("error", why) for f in asked}, now, run_id, by, 0)
        return []
    from gtm.modules.accounts.models import AccountRecord
    from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX

    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    domain = account.domain if account is not None and not account.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX) else None
    before = source.spent
    try:
        facts = await source.enrich_person(first_name=contact.first_name, last_name=contact.last_name, domain=domain, email=contact.email, linkedin_url=contact.linkedin_url, want=frozenset(asked))
    except ProviderUnavailable as error:
        outcome = "out_of_credits" if source.out_of_credits else "error"
        _log(session, asked, contact_id, {f: (outcome, str(error)[:300]) for f in asked}, now, run_id, by, source.spent - before)
        return []
    spent = source.spent - before
    if facts is None:
        _log(session, asked, contact_id, {f: ("none", reason) for f in asked}, now, run_id, by, spent)
        return []
    level = identity.assess(contact.first_name, contact.last_name, facts.first_name, facts.last_name)
    if level == identity.MISMATCH:
        who = f"Crustdata matched {facts.first_name or ''} {facts.last_name or ''}".strip()[:200] + f", not {contact.first_name} {contact.last_name}"
        _log(session, asked, contact_id, {f: ("mismatch", who) for f in asked}, now, run_id, by, spent)
        return []
    keep, outcomes, flags = set(asked), {}, []
    if "email" in keep and facts.email:
        usable, verdict, flags = await email_verdict(session, contact, account, facts, level)
        if not usable:
            keep.discard("email")
            outcomes["email"] = verdict
    raw = {k: v for k, v in (("provider_id", facts.provider_id), ("linkedin_url", facts.linkedin_url)) if v}
    changed = await commands.apply_enrichment(session, contact_id, providers._restrict(facts, keep), source=PROVIDER, raw=raw)
    mine = await session.get(ProspectRecord, contact_id)
    if "phone" in changed and mine is not None:
        mine.phone_source, mine.phone_type = PROVIDER, facts.phone_type
    notes = "; ".join(item for item in (reason, *flags) if item) or None
    for field in keep:
        got = bool(getattr(facts, field))
        if got and field in changed:
            outcomes[field] = ("found", notes if field == "email" else reason)
        elif got:
            outcomes[field] = ("kept", await providers._why_kept(session, contact, field, getattr(facts, field)))
        else:
            outcomes[field] = ("none", reason)
    if flags and "email" in changed and mine is not None:
        data = dict(mine.enrichment_data or {})
        mine.enrichment_data = {**data, "review_flags": {**(data.get("review_flags") or {}), "email": flags}}
    _log(session, asked, contact_id, outcomes, now, run_id, by, spent)
    return changed


async def still_blank(session: AsyncSession, person_id: uuid.UUID, wanted: set[str]) -> set[str]:
    """What the person still lacks of these fields; a phone Apollo has been asked to send by webhook isn't counted as blank."""
    person = await session.get(ProspectRecord, person_id)
    if person is None:
        return set()
    left = providers.blank_fields(person, phone="phone" in wanted) & wanted
    if "phone" in left and await providers.pending_reveal(session, person_id) is not None:
        left.discard("phone")
    return left


async def credits_used_24h(session: AsyncSession, now: datetime) -> int:
    return await credits_since(session, now - timedelta(hours=24))


__all__ = ["crustdata_fill", "still_blank", "stop_reason", "saved_key", "source_for", "credits_since", "credits_used_24h"]
