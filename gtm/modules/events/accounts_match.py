"""Tying a company on an event's list to an account that already exists, and working out its group from the CRM.

Nothing here creates an account. A row that matches nothing stays as the name and domain it came with until a person decides. A near match is
only a suggestion, as in the sourcing gate (sourcing/dedupe.py): a person can tell "Clari" from "Clarivate" and a rule can't.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import lifecycle
from gtm.modules.accounts.customers import customers_among
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.events import accounts_vocab as v
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.names import domain_label, near_match, normalize_name, root_domain
from gtm.platform.identity import UserRecord


@dataclass(frozen=True)
class Found:
    account_id: uuid.UUID | None = None
    kind: str = "none"  # domain | name | near | none
    suggested_id: uuid.UUID | None = None
    note: str | None = None


@dataclass
class Directory:
    """The CRM's accounts by domain and by name, loaded once per import."""

    by_domain: dict[str, uuid.UUID] = field(default_factory=dict)
    by_name: dict[str, list[uuid.UUID]] = field(default_factory=dict)
    names: dict[uuid.UUID, str] = field(default_factory=dict)
    labels: dict[str, uuid.UUID] = field(default_factory=dict)

    @classmethod
    async def load(cls, session: AsyncSession) -> Directory:
        d = cls()
        a = AccountRecord
        for row in (await session.execute(select(a.id, a.name, a.domain, a.additional_domains, a.alternative_names).where(a.deleted_at.is_(None)))).all():
            d.names[row.id] = row.name or ""
            for domain in {root_domain(row.domain), *(root_domain(x) for x in row.additional_domains or [])} - {""}:
                d.by_domain.setdefault(domain, row.id)
                if len(domain_label(domain)) >= 4:
                    d.labels.setdefault(domain_label(domain), row.id)
            for name in {normalize_name(row.name), *(normalize_name(x) for x in row.alternative_names or [])} - {""}:
                d.by_name.setdefault(name, [])
                if row.id not in d.by_name[name]:
                    d.by_name[name].append(row.id)
        return d

    def find(self, name: object, domain: object) -> Found:
        dom, norm = root_domain(domain), normalize_name(name)
        if dom and dom in self.by_domain:
            return Found(self.by_domain[dom], "domain")
        if norm and norm in self.by_name:
            ids = self.by_name[norm]
            if len(ids) == 1:
                return Found(ids[0], "name")
            return Found(None, "none", None, "More than one account has this name: pick one.")
        if dom and domain_label(dom) in self.labels:
            return Found(None, "near", self.labels[domain_label(dom)], "A similar domain is in the CRM.")
        if norm:
            for known, ids in self.by_name.items():
                if near_match(norm, known):
                    return Found(None, "near", ids[0], "A similar name is in the CRM.")
        return Found()


async def open_deals_for_account(session: AsyncSession, account_ids: list[uuid.UUID]) -> dict[uuid.UUID, DealRecord]:
    """The deal someone is working on each of these accounts, most recently worked first. Read only: a list never makes a deal."""
    if not account_ids:
        return {}
    have = set((await session.scalars(select(AccountRecord.id).where(AccountRecord.id.in_(account_ids), lifecycle.has_open_deal(AccountRecord.id)))).all())
    if not have:
        return {}
    deals = (await session.scalars(select(DealRecord).where(DealRecord.company_id.in_(have), DealRecord.deleted_at.is_(None), DealRecord.stage.not_in(lifecycle.NOT_OPEN)).order_by(DealRecord.updated_at.desc()))).all()
    found: dict[uuid.UUID, DealRecord] = {}
    for deal in deals:
        found.setdefault(deal.company_id, deal)
    return found


@dataclass(frozen=True)
class State:
    group: str
    status: str | None = None
    deal_id: uuid.UUID | None = None
    deal_stage: str | None = None
    deal_owner_id: uuid.UUID | None = None


async def states_of(session: AsyncSession, account_ids: list[uuid.UUID | None]) -> dict[uuid.UUID, State]:
    """Each account's group, worked out from deals, meetings, touches and campaigns now: a customer, an open deal, already worked, else new."""
    ids = list({i for i in account_ids if i})
    if not ids:
        return {}
    customers = await customers_among(session, ids)
    deals = await open_deals_for_account(session, ids)
    status = dict((await session.execute(select(AccountRecord.id, lifecycle.worked_out_status()).where(AccountRecord.id.in_(ids)))).tuples().all())
    people = set((await session.scalars(select(ProspectRecord.company_id).where(ProspectRecord.company_id.in_(ids)).distinct())).all())
    any_deal = set((await session.scalars(select(DealRecord.company_id).where(DealRecord.company_id.in_(ids), DealRecord.deleted_at.is_(None)).distinct())).all())
    found: dict[uuid.UUID, State] = {}
    for account_id in ids:
        deal = deals.get(account_id)
        if account_id in customers:
            group = v.CUSTOMER
        elif deal is not None:
            group = v.ACTIVE_DEAL
        elif status.get(account_id) or account_id in people or account_id in any_deal:
            group = v.PROSPECTED
        else:
            group = v.NEW
        found[account_id] = State(group, status.get(account_id), deal.id if deal else None, deal.stage if deal else None, deal.assigned_to_id if deal else None)
    return found


async def user_names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(wanted)))).tuples().all()) if wanted else {}
