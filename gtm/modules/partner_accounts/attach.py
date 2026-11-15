"""Which workspace a meeting or email with a company belongs to (spec 46.7; Rakesh, 3 Nov, choice C).

A company can be worked by both Sales and Partnerships. What the mailbox and calendar syncs find attaches to:

1. the workspace with an open deal that has one of the people on it;
2. else the workspace whose owner is on it: the deal's AE or SDR, or for Partnerships the company's partner owners;
3. else the workspace of the person whose calendar or mailbox it's in, when they're on the partnerships team and aren't a Sales owner of
   this company (so a partner rep's meeting on a shared company stays in Partnerships, A5, 14 Nov);
4. else Sales, as before Partnerships, unless only Partnerships works the company.
"""
from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from typing import Any

from sqlalchemy import column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import workspace

_rows = table("company_workspace", column("company_id", UUID), column("workspace"), column("ae_id", UUID), column("sdr_id", UUID), column("status"))
_companies = table("companies", column("id", UUID), column("assigned_to_id", UUID), column("sdr_id", UUID))
_deal_contacts = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))
_contacts = table("contacts", column("id", UUID), column("email"))


async def side_for(session: AsyncSession, company_id: uuid.UUID | None, deals: Sequence[Any], emails: Collection[str], owner_id: uuid.UUID | None) -> str:
    """The workspace for something with ``company_id``'s people, given its open ``deals`` in both workspaces."""
    if company_id is None:
        return workspace.SALES
    partner = (await session.execute(select(_rows.c.ae_id, _rows.c.sdr_id).where(_rows.c.company_id == company_id, _rows.c.workspace == workspace.PARTNER, func.coalesce(_rows.c.status, "") != "moved_to_sales"))).first()
    if partner is None:
        return workspace.SALES
    sides = {deal.workspace for deal in deals}
    if len(sides) > 1 and emails:
        on_deal = set((await session.scalars(
            select(_deal_contacts.c.deal_id).join(_contacts, _contacts.c.id == _deal_contacts.c.contact_id)
            .where(_deal_contacts.c.deal_id.in_([deal.id for deal in deals]), func.lower(_contacts.c.email).in_([email.lower() for email in emails]))
        )).all())  # fmt: skip
        found = {deal.workspace for deal in deals if deal.id in on_deal}
        if len(found) == 1:
            return found.pop()
    sales = (await session.execute(select(_companies.c.assigned_to_id, _companies.c.sdr_id).where(_companies.c.id == company_id))).first()
    owners = {
        workspace.PARTNER: {partner.ae_id, partner.sdr_id, *(owner for deal in deals if deal.workspace == workspace.PARTNER for owner in (deal.assigned_to_id, deal.sdr_id))},
        workspace.SALES: {*(sales or ()), *(owner for deal in deals if deal.workspace == workspace.SALES for owner in (deal.assigned_to_id, deal.sdr_id))},
    }  # fmt: skip
    if owner_id is not None:
        theirs = [side for side, people in owners.items() if owner_id in people]
        if len(theirs) == 1:
            return theirs[0]
    # Someone on the partnerships team who holds none of the company's Sales slots: their meeting is Partnerships'. Conservative: Sales leads and
    # anyone who owns the account or a deal on the Sales side keep today's answer, and so does anyone who isn't on the partnerships team.
    if owner_id is not None and owner_id not in owners[workspace.SALES] and owner_id in await workspace.partnerships_team(session):
        return workspace.PARTNER
    if sides == {workspace.PARTNER}:
        return workspace.PARTNER
    # Only Partnerships works it: no sales owner and no sales deal.
    return workspace.PARTNER if not sides and not any(sales or ()) else workspace.SALES
