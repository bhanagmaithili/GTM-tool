"""E47-3: a reviewed batch that sends the companies on an event's list that no account matches to the sourcing review queue, tagged with the event.

Two steps, like a bulk approval: a read-only preview that lists every company, then a create that must name the count the person saw (so the batch they
approved is the batch that is made). Only companies that were approved onto the list and carry a domain are sent; a domain an account or a sourcing row already
has is never duplicated. Nothing becomes an account and no owner is given here, and the lead rotation does not move: the reviewer (Annie for Sales; Partnerships
reviewers for a Partnerships event) gives the final approval in Account Sourcing, and approving makes the account (``link_on_approval``) and starts the normal
backlog flow. Nothing is sent and no person is added.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import repo
from gtm.modules.accounts.models import AccountRecord, SourcingBatch
from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import AGENCY_REVIEW
from gtm.platform import workspace
from gtm.platform.errors import Conflict, NotFound
from gtm.platform.types import utc_now_naive

log = logging.getLogger(__name__)
CHANNEL = "event"  # the tag the queue shows: "Event: <name>"
SOURCE_PREFIX = "event:"


class NewCompany(BaseModel):
    row_id: uuid.UUID
    name: str
    domain: str | None = None
    note: str | None = None  # why it is not sent: no domain, an account or a sourcing row already has it


class NewCompanies(BaseModel):
    will_create: int  # how many go to the review queue (the count the person must confirm)
    skipped: int
    queue: str  # whose queue they go to, in words
    items: list[NewCompany]


class NewCompaniesDone(BaseModel):
    created: int  # sent to the review queue
    skipped: int


def _section() -> str:
    return "partner" if workspace.current() in (workspace.PARTNER,) else "sales"


async def _rows(session: AsyncSession, event_id: uuid.UUID) -> list[EventAccountRecord]:
    if await session.get(EventRecord, event_id) is None:
        raise NotFound("That event doesn't exist.")
    return list((await session.scalars(
        select(EventAccountRecord).where(EventAccountRecord.event_id == event_id, EventAccountRecord.account_id.is_(None), EventAccountRecord.review_state == "approved", workspace.mine(EventAccountRecord.workspace, session))
        .order_by(EventAccountRecord.created_at, EventAccountRecord.id)
    )).all())  # fmt: skip


async def _plan(session: AsyncSession, event_id: uuid.UUID) -> tuple[list[tuple[EventAccountRecord, str]], list[NewCompany]]:
    """Who would be sent (reads only), and the rows that are left out with the reason."""
    rows = await _rows(session, event_id)
    domains = {row.id: root_domain(row.raw_domain or "") for row in rows}
    wanted = [d for d in domains.values() if d]
    have = await repo.find_by_domains(session, wanted)
    queued = set((await session.scalars(select(SourcingAccountRecord.domain).where(SourcingAccountRecord.section == _section(), SourcingAccountRecord.domain.in_(wanted), SourcingAccountRecord.is_test.is_(False)))).all()) if wanted else set()  # fmt: skip
    chosen: list[tuple[EventAccountRecord, str]] = []
    left: list[NewCompany] = []
    seen: set[str] = set()
    for row in rows:
        domain = domains[row.id]
        name = row.raw_name or domain or "Unnamed"
        if not domain:
            left.append(NewCompany(row_id=row.id, name=name, note="No domain, so it can't be sent."))
        elif domain in have or domain in queued or domain in seen:
            note = "An account with this domain already exists." if domain in have else "Already in the sourcing queue." if domain in queued else "Listed twice."
            left.append(NewCompany(row_id=row.id, name=name, domain=domain, note=note))
        else:
            seen.add(domain)
            chosen.append((row, domain))
    return chosen, left


def _queue_words() -> str:
    return "the Partnerships sourcing review queue" if _section() in ("partner",) else "Annie's sourcing review queue"


def _view(chosen: list[tuple[EventAccountRecord, str]], left: list[NewCompany]) -> NewCompanies:
    items = [NewCompany(row_id=row.id, name=row.raw_name or domain, domain=domain) for row, domain in chosen]
    return NewCompanies(will_create=len(chosen), skipped=len(left), queue=_queue_words(), items=items + left)


async def preview(session: AsyncSession, event_id: uuid.UUID) -> NewCompanies:
    return _view(*await _plan(session, event_id))


async def create(session: AsyncSession, event_id: uuid.UUID, expected: int) -> NewCompaniesDone:
    """Send the companies the preview listed to the review queue, if that is still how many there are. No account is made and no owner or rotation turn is used."""
    chosen, left = await _plan(session, event_id)
    if len(chosen) != expected:
        raise Conflict(f"The list changed: {len(chosen)} companies would be sent now, not {expected}. Look at it again.")
    if not chosen:
        return NewCompaniesDone(created=0, skipped=len(left))
    event = await session.get(EventRecord, event_id)
    name = event.name if event else "event"
    section, now = _section(), utc_now_naive()
    for row, domain in chosen:
        session.add(SourcingAccountRecord(
            id=uuid.uuid4(), section=section, motion="M3" if section in ("partner",) else "M1", domain=domain, company_name=row.raw_name or domain,
            status="pending_review" if section in ("partner",) else AGENCY_REVIEW, channel=CHANNEL, source_id=f"{SOURCE_PREFIX}{event_id}",
            research={"source": "event_list", "event": name, "event_id": str(event_id)}, research_history=[], review_loop_state="none",
            routing_notes=[{"reason": f"Event: {name}. Approved onto the event's list with no CRM account; the reviewer gives the final approval.", "routed_from": "event_list", "at": now.isoformat()}],
            created_at=now, updated_at=now,
        ))  # fmt: skip
    await session.commit()
    return NewCompaniesDone(created=len(chosen), skipped=len(left))


async def link_on_approval(session: AsyncSession, row: SourcingAccountRecord, now: datetime) -> None:
    """The reviewer approved an event row: make the account (or find the one a domain has) and tell the event's list. Never blocks the approval."""
    if row.company_id or not (row.source_id or "").startswith(SOURCE_PREFIX):
        return
    row_id, domain, company_name, source_id, event_name = row.id, row.domain, row.company_name, row.source_id, (row.research or {}).get("event") or "event"
    try:
        async with session.begin_nested():
            found = await repo.find_by_domains(session, [domain])
            account_id = found.get(domain)
            if account_id is None:
                batch = SourcingBatch(filename=f"Event list: {event_name}", status="completed", total_rows=1, processed_rows=1, created_companies=1, meta={"source": "event_list"}, created_by_name="Event list", created_at=now, updated_at=now)  # fmt: skip
                session.add(batch)
                await session.flush()
                account = AccountRecord(id=uuid.uuid4(), name=company_name, domain=domain, sourcing_batch_id=batch.id, created_by_name="Event list", events=[], use_case=[], created_at=now, updated_at=now)  # fmt: skip
                session.add(account)
                await session.flush()
                account_id = account.id
            row.company_id = account_id
            event_id = uuid.UUID(source_id.removeprefix(SOURCE_PREFIX))
            for listed in (await session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == event_id, EventAccountRecord.account_id.is_(None), EventAccountRecord.review_state == "approved").order_by(EventAccountRecord.created_at, EventAccountRecord.id))).all():
                if root_domain(listed.raw_domain or "") == domain:  # the first listing only: an event holds an account once, and a repeat stays a repeat
                    listed.account_id, listed.match_kind, listed.updated_at = account_id, "manual", now
                    break
    except Exception:  # noqa: BLE001 - linking must never undo the reviewer's decision
        log.warning("event row %s: linking its account failed", row_id, exc_info=True)
    await session.flush()
    await session.refresh(row)  # the savepoint expires what it touched; the caller reads the row next
