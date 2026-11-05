"""Which CRM account a signal names, when neither a known prospect nor the watchlist says (P0, 4 Nov).

By domain first, then by the normalized name; a LinkedIn company page's address usually spells the name. A key two live accounts
share matches neither: a wrong account would send the signal to the wrong rep, so it waits for a person instead.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from urllib.parse import unquote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing.names import normalize_name, root_domain

_COMPANY_PAGE = re.compile(r"linkedin\.com/company/([^/?#\s]+)", re.IGNORECASE)
# Kept in a key's slot when a second account has it too.
SHARED = None


@dataclass(frozen=True)
class AccountHit:
    id: uuid.UUID
    domain: str
    owned: bool
    has_ae: bool = False
    by_name: bool = False


@dataclass
class Accounts:
    by_domain: dict[str, AccountHit | None] = field(default_factory=dict)
    by_name: dict[str, AccountHit | None] = field(default_factory=dict)

    def find(self, *, domain: str | None = None, company_url: str | None = None, name: str | None = None) -> AccountHit | None:
        for value in (domain, company_url):
            key = root_domain(value) if value and "linkedin.com" not in value.lower() else ""
            if key and key in self.by_domain:
                return self.by_domain[key]
        page = _COMPANY_PAGE.search(company_url or "")
        for value in (name, unquote(page.group(1)).replace("-", " ") if page else None):
            key = normalize_name(value) if value else ""
            if key and key in self.by_name:
                hit = self.by_name[key]
                return AccountHit(hit.id, hit.domain, hit.owned, hit.has_ae, by_name=True) if hit else None
        return None


def _put(slots: dict[str, AccountHit | None], key: str, hit: AccountHit) -> None:
    if not key:
        return
    if key in slots and (slots[key] is SHARED or slots[key].id != hit.id):
        slots[key] = SHARED
    else:
        slots[key] = hit


def _aliases(value: object) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return [str(item) for item in value] if isinstance(value, list) else []


async def load_accounts(session: AsyncSession) -> Accounts:
    """Every live account, by each of its domains and its name."""
    rows = (await session.execute(
        select(AccountRecord.id, AccountRecord.name, AccountRecord.domain, AccountRecord.additional_domains, AccountRecord.assigned_to_id, AccountRecord.sdr_id).where(AccountRecord.deleted_at.is_(None))
    )).all()  # fmt: skip
    accounts = Accounts()
    for row in rows:
        hit = AccountHit(row.id, root_domain(row.domain), owned=bool(row.assigned_to_id or row.sdr_id), has_ae=row.assigned_to_id is not None)
        for domain in {hit.domain, *(root_domain(alias) for alias in _aliases(row.additional_domains))}:
            _put(accounts.by_domain, domain, hit)
        _put(accounts.by_name, normalize_name(row.name) if row.name else "", hit)
    return accounts
