"""Accounts that are gone: deleted, or merged into another. Their people's campaigns don't run and aren't shown (Rakesh, 5 Nov 2026).

Plain tables, not the models, so a query that already has the account or prospect in it doesn't correlate with these.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import Select, column, or_, select, table
from sqlalchemy.dialects.postgresql import UUID

_companies = table("companies", column("id", UUID), column("deleted_at"), column("merged_into_id", UUID))
_contacts = table("contacts", column("id", UUID), column("company_id", UUID))


def is_gone(account: Any) -> bool:
    return account is not None and (account.deleted_at is not None or account.merged_into_id is not None)


def accounts() -> Select:
    return select(_companies.c.id).where(or_(_companies.c.deleted_at.is_not(None), _companies.c.merged_into_id.is_not(None)))


def people() -> Select:
    """The prospects on a gone account: ``X.contact_id.not_in(gone.people())`` leaves their work out of a list."""
    return select(_contacts.c.id).where(_contacts.c.company_id.in_(accounts()))
