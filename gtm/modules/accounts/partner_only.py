"""Which companies belong to Partnerships alone, so Sales never lists, counts or finds them (spec 46.1, 46.15; Rakesh, 3 Nov).

A company is partner-only when it has a Partnerships row (``company_workspace``), no sales AE or SDR, and no open sales
deal. It's worked out each time, never stored, so it changes as soon as Sales takes the company on. A company with both
shows in both: as usual in Sales, and in Partnerships with "Also a sales account". Domain lookups still see every company,
as a domain belongs to one company whichever workspace works it.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import Select, column, or_, select, table, true
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts.lifecycle import open_deal_accounts
from gtm.platform import workspace

_rows = table("company_workspace", column("company_id", UUID), column("workspace"))
_companies = table("companies", column("id", UUID), column("assigned_to_id", UUID), column("sdr_id", UUID))


def partner_only_ids() -> Select[Any]:
    """The partner-only companies' ids. Read inside Sales, where ``deals`` holds only sales deals."""
    return (
        select(_rows.c.company_id).join(_companies, _companies.c.id == _rows.c.company_id)
        .where(_rows.c.workspace == workspace.PARTNER, _companies.c.assigned_to_id.is_(None), _companies.c.sdr_id.is_(None), _rows.c.company_id.not_in(open_deal_accounts()))
    )  # fmt: skip


def outside_partner_only(company_id: Any, *, nullable: bool = False) -> ColumnElement[bool]:
    """Keeps partner-only companies out of a Sales list, count or search. Partnerships' own reads don't use it."""
    if workspace.current() != workspace.SALES:
        return true()
    clause = company_id.not_in(partner_only_ids())
    return or_(company_id.is_(None), clause) if nullable else clause
