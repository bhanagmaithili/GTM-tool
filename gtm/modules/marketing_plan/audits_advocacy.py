"""Two advocacy audits that are mostly rules over CRM data, so the CRM does the checking and an agent is optional.

R-129 Reference pool check (``reference_pool``, a CRM report): for every customer with a reference permission record, four exact rules.
  no_permission  asked for a reference, or kept in the pool, without a reference permission that is granted and not expired
  overused       more than ``REST_CALLS`` reference asks in the last ``REST_DAYS`` days (the customer needs rest)
  stale_contact  the granted permission is older than ``STALE_DAYS`` (the person who agreed may have moved on)
  missing_owner  the account has no owner
R-132 Expansion sweep (``expansion_triggers``, a Studio agent): the CRM picks which customers go to the agent, so the agent never has to be trusted to skip any. A customer is left out when
  an account hold is in force, a deal on it is still open, or an expansion play on it is still proposed or accepted. If none are left the run is not made.
Nothing is sent and nothing is written to an account.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import String, column, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy.models import AdvocacyAskRecord, ClientPermissionRecord
from gtm.modules.dealcycle.vocabulary import WON_STAGE
from gtm.modules.expansion.models import ExpansionMilestoneRecord, ExpansionPlayRecord
from gtm.modules.marketing.tables import companies
from gtm.modules.sequences import holds as account_holds
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive

REST_CALLS, REST_DAYS, USE_DAYS, STALE_DAYS = 2, 30, 90, 365
CAP = 300
_deals = workspace.table("deals", column("company_id", UUID(as_uuid=True)), column("stage", String), column("deleted_at"))


def _row(account: str, issue: str, key: uuid.UUID, severity: str, detail: str, action: str) -> dict[str, Any]:
    return {"title": f"{issue.replace('_', ' ').capitalize()}: {account}", "detail": f"{detail} Suggested: {action}", "severity": severity, "fingerprint": f"reference:{key}:{issue}"}


async def reference_pool(session: AsyncSession) -> dict[str, Any]:
    today = utc_now_naive().date()
    perms: dict[uuid.UUID, list[ClientPermissionRecord]] = {}
    for p in await session.scalars(select(ClientPermissionRecord).where(ClientPermissionRecord.kind == "reference")):
        perms.setdefault(p.account_id, []).append(p)
    asks: dict[uuid.UUID, list[date]] = {}
    for a in await session.scalars(select(AdvocacyAskRecord).where(AdvocacyAskRecord.kind == "reference", AdvocacyAskRecord.asked_on >= today - timedelta(days=USE_DAYS))):
        asks.setdefault(a.account_id, []).append(a.asked_on)
    ids = sorted(set(perms) | set(asks), key=str)[:CAP]
    info = {r.id: r for r in (await session.execute(select(companies.c.id, companies.c.name, companies.c.assigned_to_id).where(companies.c.id.in_(ids)))).all()} if ids else {}
    rows: list[dict[str, Any]] = []
    for account_id in ids:
        if account_id not in info:
            continue
        name = info[account_id].name
        live = [p for p in perms.get(account_id, []) if p.status == "granted" and (p.expires_on is None or p.expires_on >= today)]
        used = asks.get(account_id, [])
        recent = [d for d in used if d >= today - timedelta(days=REST_DAYS)]
        if not live:
            rows.append(_row(name, "no_permission", account_id, "high" if used else "medium", "There is no reference permission that is granted and in date." + (f" It was asked for {len(used)} time(s) in the last {USE_DAYS} days." if used else ""), "get the sign-off, or take the customer out of the pool"))
        if len(recent) > REST_CALLS:
            rows.append(_row(name, "overused", account_id, "medium", f"{len(recent)} reference asks in the last {REST_DAYS} days.", f"give them a rest of {REST_DAYS} days before the next ask"))
        old = [p for p in live if p.granted_on and p.granted_on < today - timedelta(days=STALE_DAYS)]
        if live and len(old) == len(live):
            rows.append(_row(name, "stale_contact", account_id, "low", f"The permission was granted by {old[0].granted_by_name or 'someone'} on {old[0].granted_on}, over a year ago.", "check that person still works there and still agrees"))
        if info[account_id].assigned_to_id is None:
            rows.append(_row(name, "missing_owner", account_id, "low", "This customer has no account owner.", "give the account an owner"))
    return {"findings": rows, "summary": f"{len(ids)} reference customers checked, {len(rows)} findings.", "complete": len(ids) < CAP}


async def expansion_clients(session: AsyncSession) -> list[dict[str, Any]]:
    """The customers the expansion agent may look at: customers (a Closed Won deal) with no hold in force, no open deal and no play still proposed or accepted."""
    from gtm.modules.expansion import service as expansion

    today = utc_now_naive().date()
    known = set(await session.scalars(select(ExpansionMilestoneRecord.account_id).distinct()))
    if not known:
        return []
    customer_ids = await expansion.customers_of(session, known)
    if not customer_ids:
        return []

    async def open_deals() -> set[uuid.UUID]:
        return set(await session.scalars(select(_deals.c.company_id).where(_deals.c.company_id.in_(customer_ids), _deals.c.deleted_at.is_(None), _deals.c.stage.notin_([WON_STAGE, "closed_lost"])).distinct()))

    busy = await expansion._as_sales(session, open_deals)
    in_force = await account_holds.active(session, set(customer_ids), today)
    held = {cid for cid in customer_ids if account_holds.on(in_force, cid) is not None}
    playing = set(await session.scalars(select(ExpansionPlayRecord.account_id).where(ExpansionPlayRecord.account_id.in_(customer_ids), ExpansionPlayRecord.status.in_(["proposed", "accepted"]))))
    keep = sorted(customer_ids - busy - held - playing, key=str)[:CAP]
    if not keep:
        return []
    info = {r.id: r for r in (await session.execute(select(companies.c.id, companies.c.name, companies.c.assigned_to_id).where(companies.c.id.in_(keep)))).all()}
    miles: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for m in await session.scalars(select(ExpansionMilestoneRecord).where(ExpansionMilestoneRecord.account_id.in_(keep)).order_by(ExpansionMilestoneRecord.happened_on.desc().nullslast())):
        miles.setdefault(m.account_id, []).append({"kind": m.kind, "title": m.title, "happened_on": str(m.happened_on) if m.happened_on else None, "due_on": str(m.due_on) if m.due_on else None})
    return [{"account_id": str(i), "name": info[i].name, "owner_id": str(info[i].assigned_to_id) if info[i].assigned_to_id else None, "milestones": miles.get(i, [])[:10]} for i in keep if i in info]
