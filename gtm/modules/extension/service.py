"""Matching what a rep is looking at to the CRM.

A LinkedIn profile matches a prospect by its profile address; failing that, the extension offers prospects with the
same name (at the same company first) for the rep to confirm. A website matches an account by its domain or one of
its aliases, a company name by the name with punctuation and suffixes like "Inc." set aside. Everything comes back as
the same list rows the CRM's tables show, so the cards and the CRM never disagree.
"""
from __future__ import annotations

import re
import uuid
from urllib.parse import unquote, urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import repo as accounts_repo
from gtm.modules.accounts import service as accounts
from gtm.modules.accounts.models import AccountRecord as A
from gtm.modules.accounts.repo import AccountFilters
from gtm.modules.extension.schemas import CompanyCard, CompanyLookup, PersonLookup
from gtm.modules.marketing.service import live_deals
from gtm.modules.prospects import service as prospects
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.prospects.repo import ProspectFilters
from gtm.modules.prospects.schemas import ProspectListItem
from gtm.platform.identity import UserRecord
from gtm.platform.pagination import PageParams
from gtm.platform.schemas import PersonRef

POSSIBLE = 5
TEAM = 6
_PROFILE = re.compile(r"linkedin\.com/in/([^/?#\s]+)", re.IGNORECASE)
# Legal suffixes a company name is written with or without ("Acme Inc." is "Acme").
_SUFFIXES = ("inc", "llc", "ltd", "limited", "corp", "corporation", "co", "gmbh", "plc", "pvt", "private", "ag", "bv", "sa")
_SUFFIX_PY = re.compile(rf"\b({'|'.join(_SUFFIXES)})\b")
_SUFFIX_SQL = rf"\m({'|'.join(_SUFFIXES)})\M"


def profile_slug(url: str | None) -> str | None:
    """The public profile's handle ("jane-doe-12"), or None for anything that isn't a /in/ profile address."""
    match = _PROFILE.search(url or "")
    if not match:
        return None
    slug = unquote(match.group(1)).strip().lower()
    return slug or None


def company_key(name: str | None) -> str:
    """A company name compared without case, punctuation or a legal suffix."""
    return re.sub(r"[^a-z0-9]", "", _SUFFIX_PY.sub("", (name or "").lower()))


def _company_key_sql(column):
    return func.regexp_replace(func.regexp_replace(func.lower(column), _SUFFIX_SQL, "", "g"), "[^a-z0-9]", "", "g")


def person_name(text: str | None) -> tuple[str, str] | None:
    """First and last name from a profile's heading, without credentials ("Jane Doe, MBA") or a nickname in brackets."""
    clean = re.sub(r"\(.*?\)", " ", (text or "").split(",")[0])
    words = [word for word in re.split(r"\s+", clean) if any(ch.isalpha() for ch in word)]
    if len(words) < 2:
        return None
    return words[0], " ".join(words[1:])


def domain_candidates(value: str | None) -> list[str]:
    """The host and each parent domain down to two labels: app.acme.co.uk, acme.co.uk, co.uk is left out by length."""
    text = (value or "").strip().lower()
    host = urlparse(text if "//" in text else f"//{text}").hostname or ""
    host = host.removeprefix("www.")
    labels = [label for label in host.split(".") if label]
    if len(labels) < 2:
        return []
    return [".".join(labels[i:]) for i in range(len(labels) - 1)]


async def _prospects(session: AsyncSession, ids: list[uuid.UUID]) -> list[ProspectListItem]:
    if not ids:
        return []
    page = await prospects.list_prospects(session, ProspectFilters(ids=tuple(ids), origin="all"), "recent", PageParams(limit=len(ids), offset=0))
    order = {prospect_id: index for index, prospect_id in enumerate(ids)}
    return sorted(page.items, key=lambda item: order.get(item.id, len(order)))


async def _teams(session: AsyncSession, cards: list[CompanyCard]) -> None:
    """Fill each card's team: the account's AE and SDR, then the AEs and SDRs of its prospects."""
    ids = [card.account.id for card in cards]
    rows = (await session.execute(select(P.company_id, P.assigned_to_id, P.sdr_id).where(P.company_id.in_(ids)))).all()
    people = {person for _, ae, sdr in rows for person in (ae, sdr) if person}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(people)))).all()) if people else {}
    for card in cards:
        team = [ref for ref in (card.account.owner, card.account.sdr) if ref]
        seen = {ref.id for ref in team}
        for company_id, ae, sdr in rows:
            for person in (ae, sdr):
                if company_id == card.account.id and person and person not in seen and person in names:
                    seen.add(person)
                    team.append(PersonRef(id=person, name=names[person]))
        card.team = team[:TEAM]


async def _cards(session: AsyncSession, ids: list[uuid.UUID]) -> list[CompanyCard]:
    if not ids:
        return []
    page = await accounts.list_accounts(session, AccountFilters(ids=tuple(ids), origin="all"), "recent", PageParams(limit=len(ids), offset=0))
    deals = await live_deals(session, [item.id for item in page.items])
    order = {account_id: index for index, account_id in enumerate(ids)}
    cards = [CompanyCard(account=item, deal=deals.get(item.id), team=[]) for item in sorted(page.items, key=lambda item: order.get(item.id, len(order)))]
    await _teams(session, cards)
    return cards


async def _by_domain(session: AsyncSession, value: str | None) -> uuid.UUID | None:
    candidates = domain_candidates(value)
    found = await accounts_repo.find_by_domains(session, candidates)
    # The most specific domain wins: app.acme.com's own account over acme.com's.
    return next((found[domain] for domain in candidates if domain in found), None)


async def _by_name(session: AsyncSession, name: str | None) -> list[uuid.UUID]:
    key = company_key(name)
    if len(key) < 2:
        return []
    stmt = select(A.id).where(A.deleted_at.is_(None), _company_key_sql(A.name) == key).order_by(A.updated_at.desc()).limit(POSSIBLE)
    return list((await session.scalars(stmt)).all())


async def company(session: AsyncSession, *, domain: str | None, name: str | None) -> CompanyLookup:
    """The account a website or a company page is about: by its domain, else accounts with the same name."""
    matched = await _by_domain(session, domain)
    if matched:
        cards = await _cards(session, [matched])
        if cards:
            return CompanyLookup(company=cards[0], possible=[])
    named = await _cards(session, await _by_name(session, name))
    if len(named) == 1:
        return CompanyLookup(company=named[0], possible=[])
    return CompanyLookup(company=None, possible=named)


async def person(session: AsyncSession, *, linkedin: str | None, name: str | None, company_name: str | None, domain: str | None) -> PersonLookup:
    """The prospect a LinkedIn profile belongs to, their account, and same-name prospects when the profile isn't on file."""
    slug = profile_slug(linkedin)
    found: list[ProspectListItem] = []
    if slug:
        # The handle ends at a slash, query or the end, so "jane-doe" never matches "jane-doe-12".
        pattern = rf"/in/{re.escape(slug)}(/|\?|#|$)"
        ids = list((await session.scalars(select(P.id).where(P.linkedin_url.op("~*")(pattern)).order_by(P.updated_at.desc()).limit(2))).all())
        found = await _prospects(session, ids)
    prospect = found[0] if found else None

    card: CompanyCard | None = None
    if prospect and prospect.account:
        cards = await _cards(session, [prospect.account.id])
        card = cards[0] if cards else None
    if card is None:
        card = (await company(session, domain=domain, name=company_name)).company

    possible: list[ProspectListItem] = []
    named = person_name(name)
    if prospect is None and named:
        first, last = named
        same_name = select(P.id).where(func.lower(P.first_name) == first.lower(), func.lower(P.last_name) == last.lower())
        if card:
            # Someone of that name at the profile's company comes first.
            same_name = same_name.order_by((P.company_id == card.account.id).desc(), P.updated_at.desc())
        possible = await _prospects(session, list((await session.scalars(same_name.limit(POSSIBLE))).all()))
    return PersonLookup(prospect=prospect, possible=possible, company=card)
