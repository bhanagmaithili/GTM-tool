"""A deal's owner is its account's AE, and its SDR the account's SDR (spec 45 and 45.5).

A slot that's empty, or that points at someone who's left, is filled: when a deal is created, when it moves to a live stage, and when the account's AE or SDR changes.
A live deal and its account always match. When someone changes the account's AE or SDR, its live deals take it at that moment. A later automatic pass never overwrites a person's pick.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Iterable, NamedTuple

from sqlalchemy import DateTime, String, Text, column, or_, select, table, text, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.lifecycle import NOT_OPEN
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.dealcycle.vocabulary import LOST_STAGE, WON_STAGE
from gtm.modules.deals.models import DealRecord
from gtm.platform import workspace
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

OWNER_SET = "Owner set to the account AE"
SDR_SET = "SDR set to the account SDR"
NO_OWNER = "No owner on this deal"
FORMER = "Former user"
SDR_ROLE = "sdr"
NOT_AN_AE = "An SDR can't be the AE. Pick an AE, or put them in the SDR slot."
# Won or lost: its owner and SDR are who got the credit, so nothing fills them later.
SETTLED = (WON_STAGE, LOST_STAGE, "closed", "churned")
# Who can hold a deal: the same people who can hold an account (assignments.py). An AE can also be an SDR, but an SDR can only be an SDR (spec 45.5).
CAN_OWN = ("ceo", "superadmin", "admin", "sales_head", "ae", "sdr", "agency")
AE_ROLES = tuple(role for role in CAN_OWN if role != SDR_ROLE)
_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("type", String), column("source", String), column("content", Text),
    column("created_by_id", UUID(as_uuid=True)), column("created_at", DateTime),
)  # fmt: skip


class Change(NamedTuple):
    deal_id: uuid.UUID
    # None clears a slot that points at someone the CRM no longer has.
    taken: dict[str, Any]


def live(stage: str | None) -> bool:
    """Someone's working it now: not closed, parked or waiting to be prospected again."""
    return bool(stage) and stage not in NOT_OPEN


async def present(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> set[uuid.UUID]:
    """Who of these is still here. An id with no one behind it, or someone made inactive, is as good as nobody."""
    wanted = {who for who in ids if who}
    if not wanted:
        return set()
    return set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(wanted), UserRecord.is_active.is_(True)))).all())


def _taken(owner: Any, sdr: Any, account_owner: Any, account_sdr: Any, here: set[uuid.UUID], *, new: bool = False, same: bool = False) -> dict[str, uuid.UUID]:
    """What a deal takes from its account. ``same``: a live deal as someone changes the account, which takes whoever the account has now (spec 45.5)."""
    taken: dict[str, uuid.UUID] = {}
    if account_owner in here and (owner != account_owner if same else owner not in here):
        taken["assigned_to_id"] = account_owner
    # The SDR is credit for sourcing it, so an empty slot only takes the account's on a new deal or a live one. One who's left is replaced (spec 45.3).
    if account_sdr in here and (sdr != account_sdr if same else (new or sdr is not None) and sdr not in here):
        taken["sdr_id"] = account_sdr
    return taken


def ref(user: Any, user_id: uuid.UUID | None) -> PersonRef | None:
    """Someone on a deal or an account. Whoever's been deactivated, or isn't in the CRM at all, shows as Former user (spec 45.5)."""
    if user_id is None:
        return None
    return PersonRef(id=user_id, name=user.name if user is not None and user.is_active else FORMER)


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


async def record(session: AsyncSession, deal_id: uuid.UUID, taken: dict[str, Any], now: datetime, actor_id: uuid.UUID | None = None) -> None:
    """In the deal's history, like any other change to it."""
    said = [(words if taken[key] else f"{slot} cleared: they're no longer in the CRM") for key, words, slot in (("assigned_to_id", OWNER_SET, "Owner"), ("sdr_id", SDR_SET, "SDR")) if key in taken]
    if said:
        await session.execute(_activities.insert().values(id=uuid.uuid4(), deal_id=deal_id, type="field_change", source="system", content="; ".join(said), created_by_id=actor_id, created_at=now))


async def plan(session: AsyncSession, company_ids: Iterable[uuid.UUID] | None = None, *, sync_live: bool = False) -> list[Change]:
    """Every deal, on these accounts or on any, with a slot its account can fill. A won or lost deal is history: whose it was stays as it was.

    ``sync_live``: someone has just changed these accounts' AE or SDR, so their live deals take the same.
    """
    d, a = DealRecord, AccountRecord
    query = (
        select(d.id, d.stage, d.pipeline_type, d.assigned_to_id, d.sdr_id, a.assigned_to_id.label("account_owner"), a.sdr_id.label("account_sdr")).join(a, a.id == d.company_id)
        .where(d.deleted_at.is_(None), d.stage.not_in(SETTLED), or_(a.assigned_to_id.is_not(None), a.sdr_id.is_not(None))).order_by(d.created_at)
    )  # fmt: skip
    if company_ids is not None:
        query = query.where(d.company_id.in_(list(company_ids)))
    rows = (await session.execute(query)).all()
    here = await present(session, {who for row in rows for who in (row.assigned_to_id, row.sdr_id, row.account_owner, row.account_sdr)})
    changes = [
        Change(row.id, _taken(row.assigned_to_id, row.sdr_id, row.account_owner, row.account_sdr, here, same=sync_live and row.pipeline_type == "deal" and live(row.stage)))
        for row in rows
    ]  # fmt: skip
    return [change for change in changes if change.taken]


async def apply(session: AsyncSession, changes: list[Change], now: datetime, actor_id: uuid.UUID | None = None) -> int:
    from gtm.modules.dealcycle import repoint  # the deal cycle imports this module

    for change in changes:
        await session.execute(update(DealRecord).where(DealRecord.id == change.deal_id).values(**change.taken, updated_at=now).execution_options(synchronize_session=False))
        await record(session, change.deal_id, change.taken, now, actor_id)
    # Their waiting deal cycle drafts go from the new AE or SDR (3 Nov 2026).
    await repoint.for_deals(session, [change.deal_id for change in changes], now)
    return len(changes)


async def follow_account(session: AsyncSession, company_id: uuid.UUID, now: datetime, actor_id: uuid.UUID | None = None, *, sync_live: bool = False) -> int:
    """The account's AE or SDR changed: its deals with nobody in that slot take the new one, and with ``sync_live`` (a person chose it just now) its live deals too.
    The change is written first, so it's what's read."""
    await session.flush()
    return await apply(session, await plan(session, [company_id], sync_live=sync_live), now, actor_id)


async def dangling(session: AsyncSession) -> list[Change]:
    """Deals pointing at someone the CRM no longer has at all, and whose account can't fill the slot: they're cleared, never kept (spec 45.5)."""
    d = DealRecord
    users = select(UserRecord.id)
    rows = (await session.execute(
        select(d.id, d.assigned_to_id, d.sdr_id).where(d.deleted_at.is_(None), or_(d.assigned_to_id.not_in(users), d.sdr_id.not_in(users)))
    )).all()  # fmt: skip
    known = set((await session.scalars(users)).all())
    return [Change(row.id, {key: None for key, who in (("assigned_to_id", row.assigned_to_id), ("sdr_id", row.sdr_id)) if who is not None and who not in known}) for row in rows]


async def fill(session: AsyncSession, deal: Any, now: datetime, actor_id: uuid.UUID | None = None) -> dict[str, uuid.UUID]:
    """For a deal in hand, as it moves to a live stage."""
    taken = await missing(session, deal.company_id, deal.assigned_to_id, deal.sdr_id)
    for key, value in taken.items():
        setattr(deal, key, value)
    await record(session, deal.id, taken, now, actor_id)
    return taken


_ACCOUNT_TAKES = text(
    "UPDATE companies SET assigned_to_id = :who, assigned_rep = :name, assigned_rep_name = :name, assigned_rep_email = :email, updated_at = :now "
    "WHERE id = :company AND deleted_at IS NULL AND (assigned_to_id IS NULL OR assigned_to_id NOT IN (SELECT id FROM users WHERE is_active))"
)
# The account's prospects follow it, as the account's owners are always theirs (Rakesh, 4 Nov). A shared account's marketing prospects follow its marketing owners instead.
_PEOPLE_TAKE = text(
    "UPDATE contacts SET assigned_to_id = :who, assigned_rep_email = :email, updated_at = :now FROM companies c "
    "WHERE contacts.company_id = c.id AND c.id = :company AND contacts.assigned_to_id IS DISTINCT FROM :who "
    "AND (c.lead_origin = 'marketing' OR contacts.lead_origin IS NULL OR contacts.lead_origin <> 'marketing')"
)


async def account_takes(session: AsyncSession, deal: Any, person: Any, now: datetime, actor_id: uuid.UUID | None = None) -> bool:
    """Someone gave a live deal its owner: an account with no AE takes them too, with its prospects and other live deals (spec 45.5). An account's AE someone chose stays."""
    if deal.company_id is None or deal.pipeline_type != "deal" or not live(deal.stage):
        return False
    values = {"company": deal.company_id, "who": person.id, "name": person.name, "email": person.email, "now": now}
    if not (await session.execute(_ACCOUNT_TAKES, values)).rowcount:
        return False
    await session.execute(_PEOPLE_TAKE, values)
    await follow_account(session, deal.company_id, now, actor_id, sync_live=True)
    return True
