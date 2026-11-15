"""Which companies belong to Partnerships alone, so Sales never lists, counts or finds them (spec 46.1, 46.15; Rakesh, 3 Nov).

A company is partner-only when it has a Partnerships row (``company_workspace``), no sales AE or SDR, and no open sales
deal. It's worked out each time, never stored, so it changes as soon as Sales takes the company on. A company with both
shows in both: as usual in Sales, and in Partnerships with "Also a sales account". Domain lookups still see every company,
as a domain belongs to one company whichever workspace works it.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import Select, column, func, or_, select, table, true
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.accounts.lifecycle import open_deal_accounts
from gtm.modules.accounts.partner_vocabulary import MOVED_TO_SALES
from gtm.platform import workspace

_rows = table("company_workspace", column("company_id", UUID), column("workspace"), column("ae_id", UUID), column("sdr_id", UUID), column("status"))


def open_row() -> ColumnElement[bool]:
    """A partner row still in Partnerships: one that moved to Sales is closed and kept as history, and counts nowhere (A9b)."""
    return func.coalesce(_rows.c.status, "") != MOVED_TO_SALES
_companies = table("companies", column("id", UUID), column("assigned_to_id", UUID), column("sdr_id", UUID))


def partner_only_ids() -> Select[Any]:
    """The partner-only companies' ids. Read inside Sales, where ``deals`` holds only sales deals."""
    return (
        select(_rows.c.company_id).join(_companies, _companies.c.id == _rows.c.company_id)
        .where(_rows.c.workspace == workspace.PARTNER, open_row(), _companies.c.assigned_to_id.is_(None), _companies.c.sdr_id.is_(None), _rows.c.company_id.not_in(open_deal_accounts()))
    )  # fmt: skip


def outside_partner_only(company_id: Any, *, nullable: bool = False) -> ColumnElement[bool]:
    """Keeps partner-only companies out of a Sales list, count or search. Partnerships' own reads don't use it."""
    if workspace.current() == workspace.PARTNER:
        return true()  # Marketing keeps the exclusion: partner-only companies show there only in the read-only Partnerships view (D2)
    clause = company_id.not_in(partner_only_ids())
    return or_(company_id.is_(None), clause) if nullable else clause


def partner_company_ids() -> Select[Any]:
    """Every company Partnerships works: it has a partner row, whether or not Sales works it too."""
    return select(_rows.c.company_id).where(_rows.c.workspace == workspace.PARTNER, open_row())


def in_this_workspace(company_id: Any, *, nullable: bool = False) -> ColumnElement[bool]:
    """A list's rows by their company: in Sales, every company but the partner-only ones; in Partnerships, only its own
    companies (a row with no company isn't Partnerships')."""
    if workspace.current() == workspace.PARTNER:
        return company_id.in_(partner_company_ids())
    return outside_partner_only(company_id, nullable=nullable)


def partner_owned(company_id: Any, user_ids: Any, *, sdr: bool | None = None) -> ColumnElement[bool]:
    """Companies whose partner AE (``sdr=False``), partner SDR (``sdr=True``) or either is one of ``user_ids`` (46.4: a
    contact's own owners are Sales'; in Partnerships, a person's are their company's partner owners)."""
    slots = [_rows.c.ae_id] if sdr is False else [_rows.c.sdr_id] if sdr else [_rows.c.ae_id, _rows.c.sdr_id]
    owned = select(_rows.c.company_id).where(_rows.c.workspace == workspace.PARTNER, open_row(), or_(*(slot.in_(user_ids) for slot in slots)))
    return company_id.in_(owned)


def partner_unowned(company_id: Any) -> ColumnElement[bool]:
    """Companies Partnerships works with no partner AE or SDR yet."""
    return company_id.in_(select(_rows.c.company_id).where(_rows.c.workspace == workspace.PARTNER, open_row(), _rows.c.ae_id.is_(None), _rows.c.sdr_id.is_(None)))
