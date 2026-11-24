"""Gap-fill for existing prospects: ask Crustdata only for what the CRM lacks and Crustdata can give with this key (a LinkedIn address, a title or a business email; seniority is derived from the title by the CRM's own rule and past companies are kept with the raw answer, so neither is a gap). The email comes from person enrich's contact field (2 credits in all) and is written by the usual email rules (identity guard, role addresses never, a weak match only at the account's domain, the bounced address never again), unverified; a phone is written when the answer holds one and the person has none.

The key Rakesh entered returns profile data, not emails or phones, so a person who has a title and a LinkedIn address is never sent. A person with a LinkedIn address goes straight to person enrich (1 credit, 25 to a request);
one without is first found: by a name and company-domain search, else identified by email (the address must then pass the identity guard). A person whose answer is somebody else is dropped (mismatch), a person's own
edit is never overwritten (apply_enrichment's rule), and only the fields that were gaps are written. A person found by the search whose result already has what they lacked is not enriched at all. Each person is one provider-log row (field "profile"; the LinkedIn address found, if any, a second row) with the credits
rounded up. Nothing is asked of the dedicated contact endpoint (this key may not use it).
"""
from __future__ import annotations

import math
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.enrichment import crustdata_fill, identity, providers
from gtm.modules.prospecting.crustdata_people import CrustdataPeople, facts_from_crustdata, profile_extras, valid_profile_url
from gtm.modules.prospecting.sources import ProviderUnavailable
from gtm.modules.prospects import commands
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.errors import Unprocessable

PROVIDER = crustdata_fill.PROVIDER
GAPS = ("linkedin_url", "title", "email")
PROFILE = "profile"


def gaps_of(person: Any) -> set[str]:
    """What the CRM lacks that Crustdata can give: a LinkedIn address, a title, a business email."""
    return {name for name in GAPS if not str(getattr(person, name, None) or "").strip()}


def _log(session: AsyncSession, field: str, contact_id: uuid.UUID, outcome: str, now: datetime, by: uuid.UUID | None, reason: str | None, credits: float = 0.0) -> None:
    providers.record(session, PROVIDER, field, contact_id, outcome, now, credits=math.ceil(credits - 1e-9) if credits > 0 else 0, reason=reason[:300] if reason else None, by=by, estimated=False)


async def gap_fill_batch(session: AsyncSession, items: list[tuple[uuid.UUID, set[str]]], now: datetime, *, source: CrustdataPeople, by: uuid.UUID | None = None, reason: str | None = None) -> dict[uuid.UUID, list[str]]:
    """Fill the gaps of up to 25 people. Returns, for each, the fields that changed; never raises for a provider error (it is a row in the log for each person left unanswered)."""
    from gtm.modules.accounts.models import AccountRecord
    from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX

    out: dict[uuid.UUID, list[str]] = {pid: [] for pid, _ in items}
    stopped = await crustdata_fill.stop_reason(session, now)
    people: dict[uuid.UUID, ProspectRecord] = {}
    for pid, _ in items:
        found = await session.get(ProspectRecord, pid)
        if found is not None:
            people[pid] = found
    if stopped:
        for pid in people:
            _log(session, PROFILE, pid, "error", now, by, stopped)
        return out
    urls: dict[uuid.UUID, str] = {}
    spent: dict[uuid.UUID, float] = {pid: 0.0 for pid in people}
    answered: set[uuid.UUID] = set()  # people already given their log row (nobody found for them)
    from_search: dict[uuid.UUID, dict[str, Any]] = {}  # people whose search result was already enough
    guard: dict[uuid.UUID, bool] = {}  # a URL Crustdata found itself (not the CRM's): the profile must pass the identity guard
    try:
        for pid, wanted in items:
            person = people.get(pid)
            if person is None:
                continue
            if (person.linkedin_url or "").strip():
                if not valid_profile_url(person.linkedin_url):
                    _log(session, PROFILE, pid, "none", now, by, "Their LinkedIn address isn't a profile address: not sent")
                    answered.add(pid)
                    continue
                urls[pid] = person.linkedin_url.strip()
                continue
            if not re.search(r"[^\W\d_]", f"{person.first_name or ''}{person.last_name or ''}"):
                _log(session, PROFILE, pid, "none", now, by, "No name to search by: not sent")
                answered.add(pid)
                continue
            account = await session.get(AccountRecord, person.company_id) if person.company_id else None
            domain = account.domain if account is not None and not account.domain.endswith(UNRESOLVED_DOMAIN_SUFFIX) else None
            before = source.spent
            try:
                profile = await source.find_profile(person.first_name, person.last_name, domain, person.email)
            except ProviderUnavailable as error:
                if source.out_of_credits:
                    raise  # no credits left: every person after this one would fail the same way
                spent[pid] += source.spent - before
                _log(session, PROFILE, pid, "error", now, by, str(error), spent[pid])  # one person's failed lookup (a 5xx, a timeout) is that person's row; the others go on
                answered.add(pid)
                continue
            spent[pid] += source.spent - before
            url = facts_from_crustdata(profile).linkedin_url if profile else None
            if not url:
                why = "Not found by name and company; person identify is not allowed for this key" if person.email and "identify" in source.denied else reason
                _log(session, PROFILE, pid, "none", now, by, why, spent[pid])  # a known-denied step is a 'none', never an error
                answered.add(pid)
                continue
            urls[pid], guard[pid] = url, True
            seen = facts_from_crustdata(profile)
            if all(getattr(seen, name) for name in wanted if name in ("linkedin_url", "title")) and "email" not in wanted:
                from_search[pid] = profile  # the search result already carries everything this person was missing: no person enrich (1 credit) is bought
        with_contact = list(dict.fromkeys(urls[pid] for pid, wanted in items if "email" in wanted and pid in urls and pid not in from_search))
        plain = [url for pid, url in urls.items() if pid not in from_search and url not in with_contact]
        answers: dict[str, dict[str, Any] | None] = {}
        if with_contact:
            answers.update(await source.enrich_profiles(with_contact, contact=True))  # 2 credits a person: the profile and the contact field
        if plain:
            answers.update(await source.enrich_profiles(list(dict.fromkeys(plain))))  # 1 credit a person: only the people who lacked no email
        for pid, profile in from_search.items():
            answers[urls[pid]] = profile
    except ProviderUnavailable as error:
        outcome = "out_of_credits" if source.out_of_credits else "error"
        for pid in people:
            if pid not in answered:
                _log(session, PROFILE, pid, outcome, now, by, str(error), spent.get(pid, 0.0))
        return out
    for pid, wanted in items:
        person, url = people.get(pid), urls.get(pid)
        if person is None or url is None:
            continue
        data = answers.get(url)
        cost = spent[pid] + source.shares.get(url, 0.0)
        if data is None:
            _log(session, PROFILE, pid, "none", now, by, "Crustdata refused this address" if url in source.refused_urls else reason, cost)
            continue
        facts = facts_from_crustdata(data)
        level = identity.assess(person.first_name, person.last_name, facts.first_name, facts.last_name)
        if level == identity.MISMATCH:
            who = f"Crustdata matched {facts.first_name or ''} {facts.last_name or ''}".strip()[:200] + f", not {person.first_name} {person.last_name}"
            _log(session, PROFILE, pid, "mismatch", now, by, who, cost)
            continue
        keep: dict[str, Any] = {"provider_id": facts.provider_id, **{name: getattr(facts, name) for name in wanted if name in ("title",)}}
        keep["linkedin_url"] = url if "linkedin_url" in wanted else None
        account = await session.get(AccountRecord, person.company_id) if person.company_id else None
        if "email" in wanted and facts.email:
            usable, verdict, _flags = await crustdata_fill.email_verdict(session, person, account, facts, level)
            if usable:
                keep["email"], keep["email_verified"] = facts.email, False  # unverified, as the Apollo path leaves one it can't vouch for
            elif verdict is not None:
                _log(session, "email", pid, verdict[0], now, by, verdict[1])
        if facts.phone and not str(person.phone or "").strip():
            keep["phone"] = facts.phone  # held by Crustdata, so written; never a reason to ask
        raw = {k: v for k, v in {"provider_id": facts.provider_id, "linkedin_url": url, **profile_extras(data)}.items() if v}
        try:
            changed = await commands.apply_enrichment(session, pid, commands.PersonFacts(**keep), source=PROVIDER, raw=raw)
        except Unprocessable:
            changed = []
        if "phone" in changed:
            person.phone_source = PROVIDER
        out[pid] = changed
        _log(session, PROFILE, pid, "found" if changed else "kept", now, by, reason if changed else "Nothing new to write: they already have what Crustdata has", cost)
        if pid in guard and "linkedin_url" in changed:
            _log(session, "linkedin_url", pid, "found", now, by, reason)
        if "email" in wanted and "email" in changed:
            _log(session, "email", pid, "found", now, by, reason)
    return out
