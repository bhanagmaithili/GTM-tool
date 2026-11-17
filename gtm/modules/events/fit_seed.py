"""F6 (event fit check, stage 2): when an event ENTERS Qualified, the companies the fit research found seed its account list.

Each researched company with evidence becomes a row on the event's list with source ``fit_research``, waiting in To review (never approved here), tied to an
existing account only when its DOMAIN matches one. This never creates an account and adds nobody twice: a company already on the list (by account or by
name and domain) is skipped, so running it again changes nothing. It runs from stages.move inside its own savepoint, so a failure never stops the stage move.
Events already Qualified (or later) when this shipped never pass through here: they are left exactly as they were. Nothing is sent.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, get_args

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import accounts_match as match
from gtm.modules.events import accounts_review_state as review
from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.events.schemas import Role
from gtm.modules.sourcing.names import normalize_name, root_domain
from gtm.platform import workspace

logger = logging.getLogger(__name__)
SOURCE = "fit_research"
EVIDENCE = frozenset(
    {"named_person", "designation", "company_only"}
)  # anything else (none, empty, logo wall only, audience profile only) is not seeded; nor is a company seen only on a logo wall
_ROLES = frozenset(get_args(Role))


async def researched_companies(session: AsyncSession, event_id: uuid.UUID) -> list[dict[str, Any]]:
    """The companies the fit research named for this event, from ``event_fit_research.companies`` (a table the fit-check storage piece adds; no table, no companies).

    Row shape: ``{name, domain, role, edition, evidence: named_person | designation | company_only, titles: [..], source_url, icp_verdict, persona_match}``.
    """
    if not await session.scalar(text("SELECT to_regclass('event_fit_research') IS NOT NULL")):
        return []
    found = await session.scalar(
        text("SELECT companies FROM event_fit_research WHERE event_id = :e LIMIT 1"), {"e": event_id}
    )
    return [c for c in (found or []) if isinstance(c, dict)]


async def seed(session: AsyncSession, event: EventRecord, by: uuid.UUID | None, now: datetime) -> int:
    """Add the researched companies to the event's list, pending review. Returns how many rows were added. The caller commits."""
    companies = [
        c
        for c in await researched_companies(session, event.id)
        if c.get("evidence") in EVIDENCE and not c.get("logo_wall") and c.get("icp_verdict") != "competitor" and (str(c.get("name") or "").strip() or root_domain(c.get("domain")))
    ]
    if not companies:
        return 0
    ws = workspace.current(session)
    existing = (
        await session.scalars(
            select(EventAccountRecord).where(
                EventAccountRecord.event_id == event.id, workspace.mine(EventAccountRecord.workspace, session)
            )
        )
    ).all()
    on_accounts = {r.account_id for r in existing if r.account_id}
    on_raw = {(root_domain(r.raw_domain) or "", normalize_name(r.raw_name)) for r in existing if not r.account_id}
    directory = await match.Directory.load(session)
    added = 0
    for item in companies:
        name, domain = str(item.get("name") or "").strip()[:300], str(item.get("domain") or "").strip()[:300]
        found = directory.find(name, domain)
        account_id = (
            found.account_id if found.kind == "domain" else None
        )  # only a domain match ties it to an account; a name or near match is a suggestion for the reviewer
        key = (root_domain(domain) or "", normalize_name(name))
        if (account_id and account_id in on_accounts) or (not account_id and key in on_raw):
            continue
        role = item.get("role")
        titles = [str(t)[:200] for t in (item.get("titles") or []) if isinstance(t, str) and t.strip()][:10]
        url = item.get("source_url")
        edition = item.get("edition")
        research = {  # why it is on the list, kept as data (shown in To review), not only in the review comment
            "evidence": item.get("evidence"), "titles": titles, "source_url": url if isinstance(url, str) and url.startswith(("http://", "https://")) else None,
            "icp_verdict": str(item.get("icp_verdict"))[:40] if item.get("icp_verdict") else None, "persona_match": str(item.get("persona_match"))[:40] if item.get("persona_match") is not None else None,
            "role": role if isinstance(role, str) else None, "edition": edition if isinstance(edition, int) and not isinstance(edition, bool) else None,
        }  # fmt: skip
        row = EventAccountRecord(
            id=uuid.uuid4(), event_id=event.id, workspace=ws, account_id=account_id, raw_name=name or None, raw_domain=domain or None, match_kind="domain" if account_id else ("near" if found.suggested_id else "none"),
            suggested_account_id=None if account_id else found.suggested_id, source=SOURCE, research=research, attending=True, role=role if role in _ROLES else None, created_by_id=by, created_at=now, updated_at=now,
        )  # fmt: skip
        session.add(row)
        review.start(
            session,
            row,
            approved=False,
            by=by,
            at=now,
            comment="From fit research" + (f" ({item.get('evidence')})" if item.get("evidence") else ""),
        )
        (on_accounts.add(account_id) if account_id else on_raw.add(key))
        added += 1
    await session.flush()
    return added


async def on_qualified(session: AsyncSession, event: EventRecord, by: uuid.UUID | None, now: datetime) -> None:
    """The stage-move hook: seed once the event has just entered Qualified. A failure is logged and never stops the move."""
    try:
        async with session.begin_nested():
            await seed(session, event, by, now)
    except Exception:  # a seed that fails never stops an event being Qualified
        logger.warning("fit-research seed failed for %s", event.id, exc_info=True)
