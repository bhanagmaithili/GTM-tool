"""Prospeo, the fourth step of the contact chain: MoltSets (Studio) first, Apollo second, Crustdata third (when it is on), and a MOBILE number that all of them left blank is asked of Prospeo.

The pack is for phones (Rakesh, 26 Nov 2026): only a person without a phone is looked up, and the email that comes back with a mobile at no extra charge is kept when
the person has none ("phone first, then emails"). Nothing is asked for an email alone. There is no credit cap. It follows the rules of the steps before it: blanks are filled, a person's own
edit is never overwritten, an answer for someone else is dropped by the identity guard, a role address is never written, a masked value is never written, and a person already asked is not
asked again for RECHECK days. Every call is a row in the provider log, its credits worked out from what was found (the answer holds no price). It only looks at the people of a run while its
switch is on: contacts that are already blank are not dug up.
It stops without an error to chase when its switch is off (the default) and for an hour after Prospeo says the account is out of credits. There is no cap and no end date.
The key is the one saved on Settings > Integrations, read whether or not that card's own switch is on.
"""
from __future__ import annotations

import math
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.prospeo import ProspeoClient
from gtm.modules.enrichment import identity, providers
from gtm.modules.enrichment.crustdata_fill import email_verdict, still_blank
from gtm.modules.enrichment.models import ProviderCallRecord
from gtm.modules.prospecting.prospeo_people import ProspeoPeople
from gtm.modules.prospecting.sources import ProviderUnavailable
from gtm.modules.prospects import commands
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.tool_sync import service as tool_service

PROVIDER = "prospeo"
STOP_AFTER_OUT = timedelta(hours=1)
FIELDS = ("phone",)  # what Prospeo is asked for; the email that comes with a mobile is kept when the person has none, a LinkedIn address it knows is not used


async def saved_key(session: AsyncSession) -> str | None:
    row = await tool_service.peek(session, PROVIDER)
    return tool_service._secrets(row).get("api_key") or None


async def source_for(session: AsyncSession) -> ProspeoPeople | None:
    key = await saved_key(session)
    if not key:
        return None
    return ProspeoPeople(ProspeoClient(key))


async def credits_since(session: AsyncSession, since: datetime, *, run_id: uuid.UUID | None = None) -> int:
    query = select(func.coalesce(func.sum(ProviderCallRecord.credits), 0)).where(ProviderCallRecord.provider == PROVIDER, ProviderCallRecord.at >= since)
    if run_id is not None:
        query = query.where(ProviderCallRecord.run_id == run_id)
    return int(await session.scalar(query) or 0)


async def stop_reason(session: AsyncSession, now: datetime) -> str | None:
    """Why Prospeo isn't asked right now, in plain words, or None."""
    broke = await session.scalar(select(ProviderCallRecord.id).where(ProviderCallRecord.provider == PROVIDER, ProviderCallRecord.outcome == "out_of_credits", ProviderCallRecord.at >= now - STOP_AFTER_OUT).limit(1))
    if broke is not None:
        return "Prospeo said the account is out of credits, so it isn't asked again for an hour."
    return None


def _log(session: AsyncSession, fields: list[str], contact_id: uuid.UUID, outcomes: dict[str, tuple[str, str | None]], now: datetime, run_id: uuid.UUID | None, by: uuid.UUID | None, spent: float) -> None:
    """One row a field; the whole call's credits (rounded up) ride on the first row so the log adds up to what was spent."""
    whole = math.ceil(spent - 1e-9) if spent > 0 else 0
    for index, field in enumerate(fields):
        outcome, why = outcomes[field]
        providers.record(session, PROVIDER, field, contact_id, outcome, now, run_id=run_id, credits=whole if index == 0 else 0, reason=why, by=by, estimated=True)


async def prospeo_fill(session: AsyncSession, contact_id: uuid.UUID, fields: set[str], now: datetime, *, run_id: uuid.UUID | None = None, by: uuid.UUID | None = None, reason: str | None = None, force: bool = False, source: ProspeoPeople | None = None) -> list[str]:  # fmt: skip
    """Ask Prospeo for these fields of one person and write what comes back by the usual rule. Returns the fields that changed; never raises for a provider error."""
    contact = await session.get(ProspectRecord, contact_id)
    source = source or await source_for(session)
    asked = []
    for field in FIELDS:
        if field in fields and (force or not await providers.asked_recently(session, contact_id, field, now, PROVIDER)):
            asked.append(field)
    if not asked:
        return []
    stopped = await stop_reason(session, now)
    if contact is None or source is None or stopped:
        why = "The person is gone." if contact is None else stopped or "Prospeo isn't connected: no API key is saved."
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
        who = f"Prospeo matched {facts.first_name or ''} {facts.last_name or ''}".strip()[:200] + f", not {contact.first_name} {contact.last_name}"
        _log(session, asked, contact_id, {f: ("mismatch", who) for f in asked}, now, run_id, by, spent)
        return []
    keep, outcomes, flags = set(asked), {}, []
    free_email = bool(facts.email) and (not (contact.email or "").strip() or contact.email_status == "bounced")
    if free_email:
        keep.add("email")  # it came with the mobile at no extra charge: kept when the person has none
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
    _log(session, [f for f in (*asked, *(["email"] if "email" in keep and "email" not in asked else [])) if f in outcomes], contact_id, outcomes, now, run_id, by, spent)
    return changed


async def credits_used_24h(session: AsyncSession, now: datetime) -> int:
    return await credits_since(session, now - timedelta(hours=24))


__all__ = ["prospeo_fill", "still_blank", "stop_reason", "saved_key", "source_for", "credits_since", "credits_used_24h"]
