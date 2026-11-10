"""Find the LinkedIn page of the person a Sales Navigator alert is about (Rakesh, 10 Nov 2026).

A Sales Navigator alert only carries an internal /sales/ address, so a rep had to search for the person's name and company by hand, and
nearly always the first Google result was right. This does that search: Google's results through treg first, then Exa through treg when
Google gave nothing sure. A result counts only if it is a linkedin.com/in/ page, its title has the person's first and last name, and the
title or snippet has the company. Found once per item and kept; no sure match leaves the card as it was. A few a minute and a day's cap,
each call logged in ai_calls. Nothing runs unless TREG_TOKEN is set.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import treg
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_watch.engage import PROFILE
from gtm.modules.linkedin_watch.models import EngageItemRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import ai

log = logging.getLogger(__name__)
_i = EngageItemRecord
PER_PASS = 8  # the pass runs every minute
DAILY_CAP = 300  # items searched in 24 hours
FEATURE = "engage_profile"
_SUFFIXES = {"inc", "llc", "ltd", "limited", "corp", "corporation", "co", "company", "plc", "gmbh", "sa", "ag", "bv", "pvt", "private", "holdings", "group", "the"}


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold()
    return re.sub(r"[^a-z0-9]+", " ", folded).strip()


def _words(text: str) -> list[str]:
    return _plain(text).split()


def matches(title: str, snippet: str, url: str, name: str, company: str) -> bool:
    """A linkedin.com/in/ page whose title names the person and whose title or snippet names the company."""
    if not PROFILE.match(url):
        return False
    person = _words(name)
    if len(person) < 2:
        return False
    heading = f" {_plain(title)} "
    if not all(f" {word} " in heading for word in (person[0], person[-1])):
        return False
    core = [word for word in _words(company) if word not in _SUFFIXES]
    if not core:
        return False
    body = f" {_plain(title)} {_plain(snippet)} "
    return all(f" {word} " in body for word in core)


def pick(hits: list[treg.Hit], name: str, company: str) -> str | None:
    """The first result in the engine's own order that passes, as a clean profile address."""
    for hit in hits:
        if matches(hit.title, hit.snippet, hit.url, name, company):
            found = PROFILE.match(hit.url)
            return found[0].replace("http://", "https://") if found else None
    return None


async def find(web: treg.TregClient, name: str, company: str) -> tuple[str | None, Literal["google", "exa", "none"], list[treg.Call]]:
    calls: list[treg.Call] = []
    google = await web.search(f'"{name}" "{company}" site:linkedin.com/in')
    calls += google.calls
    if (url := pick(google.hits, name, company)):
        return url, "google", calls
    if google.error and "treg" in google.error:
        return None, "none", calls  # A spent balance or a blocked token: nothing else will answer either.
    exa = await web.search_exa(f"{name} {company} LinkedIn", domain="linkedin.com")
    calls += exa.calls
    if (url := pick(exa.hits, name, company)):
        return url, "exa", calls
    return None, "none", calls


async def run(session: AsyncSession, now: datetime, web: treg.TregClient | None = None) -> int:
    """Look up the next few items that have no profile address. Returns how many it found."""
    if web is None:
        from gtm.modules.research import web as research_web

        web = research_web.client({"feature": FEATURE})
    if web is None:
        return 0
    searched = await session.scalar(select(func.count()).select_from(_i).where(_i.found_profile_at >= now - timedelta(days=1), _i.found_profile_via.in_(("google", "exa", "none")))) or 0
    room = min(PER_PASS, DAILY_CAP - searched)
    if room <= 0:
        return 0
    rows = (await session.execute(
        select(_i, AccountRecord.name).join(AccountRecord, AccountRecord.id == _i.company_id)
        .where(_i.closed_at.is_(None), _i.is_test.is_(False), _i.kind == "profile", _i.person_name.is_not(None), _i.found_profile_at.is_(None), _i.post_ref.is_(None))
        .order_by(_i.high_intent.desc(), _i.created_at.desc()).limit(room * 4)
    )).all()  # fmt: skip
    found = done = 0
    asked: dict[tuple[object, str], tuple[str | None, str, list[treg.Call]]] = {}
    for item, company in rows:
        if done >= room:
            break
        name = (item.person_name or "").strip()
        if PROFILE.match(item.person_url or "") or await _known(session, item, name):
            item.found_profile_at, item.found_profile_via = now, "crm"  # Nothing to look for.
            continue
        # The AE's and the SDR's cards are two items for one person: one search does for both.
        key = (item.company_id, name.casefold())
        if key not in asked:
            asked[key] = await find(web, name, company)
            done += 1
        url, via, calls = asked[key]
        asked[key] = (url, via, [])  # Billed once.
        for call in calls:
            ai.log_spend(session, user_id=None, feature=FEATURE, service=f"treg:{call.endpoint}", cost=call.cost, latency_ms=call.latency_ms, outcome="ok" if call.ok else "error")
        if calls and not any(call.ok for call in calls):
            log.warning("profile lookup: no search provider answered")
            break  # Try again next pass; nothing is marked.
        item.found_profile_url, item.found_profile_via, item.found_profile_at = url, via, now
        found += 1 if url else 0
    return found


async def _known(session: AsyncSession, item: EngageItemRecord, name: str) -> bool:
    """The CRM already has this person's page: their prospect, or one of that name at the account."""
    rows = (await session.scalars(select(ProspectRecord.linkedin_url).where(ProspectRecord.company_id == item.company_id, ProspectRecord.linkedin_url.is_not(None), func.lower(func.concat(ProspectRecord.first_name, " ", ProspectRecord.last_name)) == name.lower()))).all()
    return any(PROFILE.match(url or "") for url in rows)
