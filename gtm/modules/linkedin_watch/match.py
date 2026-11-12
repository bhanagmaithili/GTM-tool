"""Who a post's author is in the CRM (spec 47.2): their company's status, deal stage, AE and SDR, or nothing when we don't know them.

The person comes first (their LinkedIn address against our contacts), then the company they say they work at, by name. A company on the
watch list as a competitor is a competitor, not an account.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.dealcycle.vocabulary import WON_STAGE
from gtm.modules.deals.models import DealRecord
from gtm.modules.linkedin_watch.models import PostRecord, WatchProfileRecord
from gtm.modules.watchtower.matching import contacts_by_person, person_key
from gtm.platform.identity import UserRecord

# A deal past qualification is "qualified", an earlier one "open_deal" (spec 47.2). Everything else closed leaves the account as "in research".
QUALIFIED_STAGES = frozenset({"qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review", "workshop"})
OPEN_STAGES = frozenset({"reprospect", "discovery_scheduled", "discovery_done", "demo_scheduled", "demo_done"})
_RANK = {"client": 0, "qualified": 1, "open_deal": 2, "backlog": 3, "not_a_fit": 4, "in_research": 5}
# Matched again after this long if the post is still waiting, since the account may have moved on.
STALE_AFTER = timedelta(days=1)
_AT = re.compile(r"\s(?:at|@)\s+([^|,·•\n]+?)\s*(?:[|,·•\n]|$)", re.IGNORECASE)


def company_text(post: PostRecord) -> str | None:
    """The company the author says they work for: its own field, or the last "at X" in their headline."""
    if (post.author_company or "").strip():
        return post.author_company.strip()
    found = _AT.findall(post.author_headline or "")
    return found[-1].strip() if found else None


def _status_of(account: AccountRecord, deals: list[DealRecord]) -> tuple[str, str | None]:
    best: tuple[str, str | None] = ("in_research", None)
    for deal in deals:
        stage = deal.stage
        status = "client" if stage == WON_STAGE else "qualified" if stage in QUALIFIED_STAGES else "open_deal" if stage in OPEN_STAGES else "backlog" if stage == "backlog" else "not_a_fit" if stage == "not_a_fit" else None
        if status and _RANK[status] < _RANK[best[0]]:
            best = (status, stage)
    if best[0] == "in_research" and (account.disposition == "not_a_fit" or (account.account_status or "").lower() == "not_a_fit"):
        return "not_a_fit", None
    return best


async def competitor_companies(session: AsyncSession) -> list[str]:
    """The companies on the watch list marked as competitors, as the classifier is told them."""
    rows = (await session.scalars(select(WatchProfileRecord.company).where(WatchProfileRecord.type == "competitor", WatchProfileRecord.company.is_not(None), WatchProfileRecord.archived_at.is_(None)))).all()
    return sorted({row.strip() for row in rows if row and row.strip()})


async def match_posts(session: AsyncSession, posts: list[PostRecord], now: datetime, *, refresh: bool = False) -> int:
    """Set each post's CRM match. A post that matched nothing is still marked as looked at, so it isn't looked for on every tick."""
    todo = [post for post in posts if post.crm_matched_at is None or (refresh and now - post.crm_matched_at > STALE_AFTER)]
    if not todo:
        return 0
    competitors = {name.lower() for name in await competitor_companies(session)}
    keys = {key for post in todo if (key := person_key(post.author_url))}
    by_person = await contacts_by_person(session, keys)
    names = {text.lower() for post in todo if (text := company_text(post)) and text.lower() not in competitors}
    by_name: dict[str, uuid.UUID] = {}
    if names:
        for account_id, name in (await session.execute(select(AccountRecord.id, func.lower(AccountRecord.name)).where(func.lower(AccountRecord.name).in_(names), AccountRecord.deleted_at.is_(None)))).all():
            by_name.setdefault(name, account_id)
    chosen: dict[uuid.UUID, uuid.UUID | None] = {}
    for post in todo:
        text = (company_text(post) or "").lower()
        hit = by_person.get(person_key(post.author_url) or "")
        chosen[post.id] = None if text in competitors else (hit.company_id if hit else by_name.get(text))
    ids = {account_id for account_id in chosen.values() if account_id}
    accounts = {row.id: row for row in (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(ids)))).all()} if ids else {}
    deals: dict[uuid.UUID, list[DealRecord]] = {}
    if ids:
        for deal in (await session.scalars(select(DealRecord).where(DealRecord.company_id.in_(ids), DealRecord.deleted_at.is_(None)))).all():
            deals.setdefault(deal.company_id, []).append(deal)
    owners = {row.id: row.name for row in (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({a.assigned_to_id for a in accounts.values()} | {a.sdr_id for a in accounts.values()} - {None})))).all()} if accounts else {}  # fmt: skip
    for post in todo:
        account = accounts.get(chosen[post.id]) if chosen[post.id] else None
        post.crm_matched_at = now
        if account is not None:
            status, stage = _status_of(account, deals.get(account.id, []))
            post.crm_company_id, post.crm_status, post.crm_deal_stage, post.crm_domain = account.id, status, stage, account.domain
            post.crm_ae, post.crm_sdr = owners.get(account.assigned_to_id), owners.get(account.sdr_id)
        else:
            is_competitor = (company_text(post) or "").lower() in competitors
            post.crm_company_id, post.crm_status, post.crm_deal_stage, post.crm_domain, post.crm_ae, post.crm_sdr = None, "competitor" if is_competitor else None, None, None, None, None
    return len(todo)


def crm_match_of(post: PostRecord) -> dict[str, Any] | None:
    """What the classifier is told about the author's company (47.2), or null when we don't know it."""
    if not post.crm_status:
        return None
    return {"company_id": str(post.crm_company_id) if post.crm_company_id else None, "company": company_text(post), "domain": post.crm_domain, "status": post.crm_status, "deal_stage": post.crm_deal_stage, "ae": post.crm_ae, "sdr": post.crm_sdr}
