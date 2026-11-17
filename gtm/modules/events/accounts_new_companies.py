"""E47-3: a reviewed batch that makes CRM accounts for the companies on an event's list that no account matches, owners from the lead rotation.

Two steps, like a bulk approval: a read-only preview that lists every company and who would own it, then a create that must name the count the person saw
(so the batch they approved is the batch that is made). Only companies that were approved onto the list and carry a domain are made; a domain an account
already has is never duplicated. The owner of each comes from Settings -> Lead routing (the next person in the rotation, passing over anyone not active); the
rotation moves as owners are given. Nothing is sent and no person is added.
"""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import repo
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.service import NewAccount, create_accounts
from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.intake import routing
from gtm.modules.sourcing.names import root_domain
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

TERRITORY = "us"  # a new company has no country yet: the US rotation takes it, and the owner can be changed on the account afterwards


class NewCompany(BaseModel):
    row_id: uuid.UUID
    name: str
    domain: str | None = None
    owner: PersonRef | None = None
    note: str | None = None  # why it is not made: no domain, or an account already has it


class NewCompanies(BaseModel):
    will_create: int
    skipped: int
    no_rotation: bool
    items: list[NewCompany]


class NewCompaniesDone(BaseModel):
    created: int
    skipped: int


async def _rows(session: AsyncSession, event_id: uuid.UUID) -> list[EventAccountRecord]:
    if await session.get(EventRecord, event_id) is None:
        raise NotFound("That event doesn't exist.")
    return list((await session.scalars(
        select(EventAccountRecord).where(EventAccountRecord.event_id == event_id, EventAccountRecord.account_id.is_(None), EventAccountRecord.review_state == "approved", workspace.mine(EventAccountRecord.workspace, session))
        .order_by(EventAccountRecord.created_at, EventAccountRecord.id)
    )).all())  # fmt: skip


async def _plan(
    session: AsyncSession, event_id: uuid.UUID
) -> tuple[list[tuple[EventAccountRecord, str, UserRecord | None]], list[NewCompany]]:
    """Who would be made and who owns each (reads only), and the rows that are left out with the reason."""
    rows = await _rows(session, event_id)
    domains = {row.id: root_domain(row.raw_domain or "") for row in rows}
    have = await repo.find_by_domains(session, [d for d in domains.values() if d])
    row_cfg, settings = await routing.load(session)
    active = set((await session.scalars(select(UserRecord.id).where(UserRecord.is_active.is_(True)))).all())
    last: dict[str, Any] = dict((row_cfg.last_pick if row_cfg else None) or {})
    chosen: list[tuple[EventAccountRecord, str, UserRecord | None]] = []
    left: list[NewCompany] = []
    seen: set[str] = set()
    for row in rows:
        domain = domains[row.id]
        if not domain:
            left.append(
                NewCompany(row_id=row.id, name=row.raw_name or "Unnamed", note="No domain, so it can't be made.")
            )
        elif domain in have or domain in seen:
            left.append(
                NewCompany(
                    row_id=row.id,
                    name=row.raw_name or domain,
                    domain=domain,
                    note="An account with this domain already exists." if domain in have else "Listed twice.",
                )
            )
        else:
            seen.add(domain)
            member = routing.next_member(settings, last, TERRITORY, active)
            if member is not None:
                last[TERRITORY] = str(member.user_id)
            chosen.append((row, domain, await session.get(UserRecord, member.user_id) if member else None))
    return chosen, left


def _view(chosen: list[tuple[EventAccountRecord, str, UserRecord | None]], left: list[NewCompany]) -> NewCompanies:
    items = [
        NewCompany(
            row_id=row.id,
            name=row.raw_name or domain,
            domain=domain,
            owner=PersonRef(id=user.id, name=user.name or user.email) if user else None,
        )
        for row, domain, user in chosen
    ]
    return NewCompanies(
        will_create=len(chosen),
        skipped=len(left),
        no_rotation=any(user is None for _r, _d, user in chosen),
        items=items + left,
    )


async def preview(session: AsyncSession, event_id: uuid.UUID) -> NewCompanies:
    return _view(*await _plan(session, event_id))


async def create(session: AsyncSession, actor: Actor, event_id: uuid.UUID, expected: int) -> NewCompaniesDone:
    """Make the accounts the preview listed, if that is still how many there are. Marketing's workspace only (Sales and Partnerships parity waits for a decision)."""
    if workspace.current(session) != workspace.MARKETING:
        raise Unprocessable("Making accounts from an event list is a Marketing step for now.")
    chosen, left = await _plan(session, event_id)
    if len(chosen) != expected:
        raise Conflict(
            f"The list changed: {len(chosen)} companies would be made now, not {expected}. Look at it again."
        )
    if not chosen:
        return NewCompaniesDone(created=0, skipped=len(left))
    event = await session.get(EventRecord, event_id)
    made = await create_accounts(session, actor, [NewAccount(name=row.raw_name or domain, domain=domain, source="event_list", facts={"event": event.name if event else None}) for row, domain, _u in chosen],
                                 batch_label=f"Event list: {event.name if event else 'event'}")  # fmt: skip
    by_domain = await repo.find_by_domains(session, [d for _r, d, _u in chosen])
    now = utc_now_naive()
    for row, domain, user in chosen:
        account_id = by_domain.get(domain)
        if account_id not in made:
            continue
        ae = user.id if user and user.role == "ae" else None
        sdr = user.id if user and user.role != "ae" else None
        await session.execute(
            update(AccountRecord)
            .where(AccountRecord.id == account_id)
            .values(assigned_to_id=ae, sdr_id=sdr, updated_at=now)
        )
        row.account_id, row.match_kind, row.owner_ae_id, row.owner_sdr_id, row.updated_at = (
            account_id,
            "manual",
            ae,
            sdr,
            now,
        )
        if user is not None:
            await routing.record_pick(session, user.id, TERRITORY)
    await session.commit()
    return NewCompaniesDone(created=len(made), skipped=len(left))
