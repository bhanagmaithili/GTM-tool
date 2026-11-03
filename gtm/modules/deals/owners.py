"""A deal's owner is its account's AE, and its SDR the account's SDR, unless someone chose otherwise (spec 45).

Only a slot that's empty, or that points at someone who's left, is filled. One a person set stays.
It happens when a deal is created, when it moves to a live stage, and when the account's AE or SDR changes.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Iterable, NamedTuple

from sqlalchemy import DateTime, String, Text, column, or_, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.lifecycle import NOT_OPEN
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.dealcycle.vocabulary import LOST_STAGE, WON_STAGE
from gtm.modules.deals.models import DealRecord
from gtm.platform import workspace
from gtm.platform.identity import UserRecord

OWNER_SET = "Owner set to the account AE"
SDR_SET = "SDR set to the account SDR"
NO_OWNER = "No owner on this deal"
# Won or lost: its owner and SDR are who got the credit, so nothing fills them later.
SETTLED = (WON_STAGE, LOST_STAGE, "closed", "churned")
# Who can hold a deal: the same people who can hold an account (assignments.py).
CAN_OWN = ("ceo", "superadmin", "admin", "sales_head", "ae", "sdr", "agency")
_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("type", String), column("source", String), column("content", Text),
    column("created_by_id", UUID(as_uuid=True)), column("created_at", DateTime),
)  # fmt: skip


class Change(NamedTuple):
    deal_id: uuid.UUID
    taken: dict[str, uuid.UUID]


def live(stage: str | None) -> bool:
    """Someone's working it now: not closed, parked or waiting to be prospected again."""
    return bool(stage) and stage not in NOT_OPEN


async def present(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> set[uuid.UUID]:
    """Who of these is still here. An id with no one behind it, or someone made inactive, is as good as nobody."""
    wanted = {who for who in ids if who}
    if not wanted:
        return set()
    return set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(wanted), UserRecord.is_active.is_(True)))).all())


def _taken(owner: Any, sdr: Any, account_owner: Any, account_sdr: Any, here: set[uuid.UUID], *, new: bool = False) -> dict[str, uuid.UUID]:
    taken: dict[str, uuid.UUID] = {}
    if owner not in here and account_owner in here:
        taken["assigned_to_id"] = account_owner
    # The SDR is credit for sourcing it, so an empty slot only takes the account's on a new deal. One who's left is replaced (spec 45.3).
    if (new or sdr is not None) and sdr not in here and account_sdr in here:
        taken["sdr_id"] = account_sdr
    return taken


async def missing(session: AsyncSession, company_id: uuid.UUID | None, owner: uuid.UUID | None, sdr: uuid.UUID | None, *, new: bool = False) -> dict[str, uuid.UUID]:
    """What a deal on this account with this owner and SDR takes from the account. Nothing, when both are someone who's here.

    The account's AE and SDR are its sales owners, so a partner deal never takes them (spec 46.4).
    """
    if workspace.current(session) == workspace.PARTNER:
        return {}
    account = await session.get(AccountRecord, company_id) if company_id else None
    if account is None:
        return {}
    return _taken(owner, sdr, account.assigned_to_id, account.sdr_id, await present(session, (owner, sdr, account.assigned_to_id, account.sdr_id)), new=new)


async def record(session: AsyncSession, deal_id: uuid.UUID, taken: dict[str, uuid.UUID], now: datetime, actor_id: uuid.UUID | None = None) -> None:
    """In the deal's history, like any other change to it."""
    said = [words for key, words in (("assigned_to_id", OWNER_SET), ("sdr_id", SDR_SET)) if key in taken]
    if said:
        await session.execute(_activities.insert().values(id=uuid.uuid4(), deal_id=deal_id, type="field_change", source="system", content="; ".join(said), created_by_id=actor_id, created_at=now))


async def plan(session: AsyncSession, company_ids: Iterable[uuid.UUID] | None = None) -> list[Change]:
    """Every deal, on these accounts or on any, with a slot its account can fill. A won or lost deal is history: whose it was stays as it was."""
    d, a = DealRecord, AccountRecord
    query = (
        select(d.id, d.assigned_to_id, d.sdr_id, a.assigned_to_id.label("account_owner"), a.sdr_id.label("account_sdr")).join(a, a.id == d.company_id)
        .where(d.deleted_at.is_(None), d.stage.not_in(SETTLED), or_(a.assigned_to_id.is_not(None), a.sdr_id.is_not(None))).order_by(d.created_at)
    )  # fmt: skip
    if company_ids is not None:
        query = query.where(d.company_id.in_(list(company_ids)))
    rows = (await session.execute(query)).all()
    here = await present(session, {who for row in rows for who in (row.assigned_to_id, row.sdr_id, row.account_owner, row.account_sdr)})
    changes = [Change(row.id, _taken(row.assigned_to_id, row.sdr_id, row.account_owner, row.account_sdr, here)) for row in rows]
    return [change for change in changes if change.taken]


async def apply(session: AsyncSession, changes: list[Change], now: datetime, actor_id: uuid.UUID | None = None) -> int:
    for change in changes:
        await session.execute(update(DealRecord).where(DealRecord.id == change.deal_id).values(**change.taken, updated_at=now).execution_options(synchronize_session=False))
        await record(session, change.deal_id, change.taken, now, actor_id)
    return len(changes)


async def follow_account(session: AsyncSession, company_id: uuid.UUID, now: datetime, actor_id: uuid.UUID | None = None) -> int:
    """The account's AE or SDR changed: its deals with nobody in that slot take the new one. The change is written first, so it's what's read."""
    await session.flush()
    return await apply(session, await plan(session, [company_id]), now, actor_id)


async def fill(session: AsyncSession, deal: Any, now: datetime, actor_id: uuid.UUID | None = None) -> dict[str, uuid.UUID]:
    """For a deal in hand, as it moves to a live stage."""
    taken = await missing(session, deal.company_id, deal.assigned_to_id, deal.sdr_id)
    for key, value in taken.items():
        setattr(deal, key, value)
    await record(session, deal.id, taken, now, actor_id)
    return taken
