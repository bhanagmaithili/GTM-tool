"""Which CRM account a signal names, when neither a known prospect nor the watchlist says (P0, 4 Nov).

By domain first, then by the normalized name, its own or one a person confirmed for it (its alternative names); a LinkedIn company
page's address usually spells the name. A key two live accounts
share matches neither: a wrong account would send the signal to the wrong rep, so it waits for a person instead.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field, replace
from urllib.parse import unquote

from sqlalchemy import column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing.names import normalize_name, root_domain
from gtm.platform.identity import UserRecord

_COMPANY_PAGE = re.compile(r"linkedin\.com/company/([^/?#\s]+)", re.IGNORECASE)
_partner = table("company_workspace", column("company_id", UUID), column("workspace"), column("ae_id", UUID))
# Kept in a key's slot when a second account has it too.
SHARED = None


@dataclass(frozen=True)
class AccountHit:
    id: uuid.UUID
    domain: str
    owned: bool  # an active AE or SDR
    has_ae: bool = False  # an active AE: only that takes a signal off Unmatched (Rakesh, 5 Nov)
    ae_left: bool = False  # its AE has left (deactivated): it waits for Annie like one with no AE
    by_name: bool = False
    # Only Partnerships works it: no sales AE or SDR assigned, and an active partner AE. Its signals go to them (Rakesh, 5 Nov).
    partner_ae: uuid.UUID | None = None


@dataclass
class Accounts:
    by_domain: dict[str, AccountHit | None] = field(default_factory=dict)
    by_name: dict[str, AccountHit | None] = field(default_factory=dict)
    by_id: dict[uuid.UUID, AccountHit] = field(default_factory=dict)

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
                return replace(hit, by_name=True) if hit else None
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
    """Every live account, by each of its domains, its alternative names and its name."""
    rows = (await session.execute(
        select(AccountRecord.id, AccountRecord.name, AccountRecord.domain, AccountRecord.additional_domains, AccountRecord.alternative_names, AccountRecord.assigned_to_id, AccountRecord.sdr_id)
        .where(AccountRecord.deleted_at.is_(None))
    )).all()  # fmt: skip
    gone = set((await session.scalars(select(UserRecord.id).where(UserRecord.is_active.is_(False)))).all())
    partner_aes = dict((await session.execute(select(_partner.c.company_id, _partner.c.ae_id).where(_partner.c.workspace == "partner", _partner.c.ae_id.is_not(None)))).tuples().all())
    accounts = Accounts()
    for row in rows:
        ae = row.assigned_to_id if row.assigned_to_id not in gone else None
        sdr = row.sdr_id if row.sdr_id not in gone else None
        partner_ae = partner_aes.get(row.id) if row.assigned_to_id is None and row.sdr_id is None and partner_aes.get(row.id) not in gone else None
        hit = AccountHit(row.id, root_domain(row.domain), owned=bool(ae or sdr), has_ae=ae is not None, ae_left=row.assigned_to_id is not None and ae is None, partner_ae=partner_ae)
        for domain in {hit.domain, *(root_domain(alias) for alias in _aliases(row.additional_domains))}:
            _put(accounts.by_domain, domain, hit)
        # An alternative name counts as a name, in the shared-name rule too (CRM Agent, 5 Nov).
        for name in {normalize_name(row.name) if row.name else "", *(normalize_name(alias) for alias in _aliases(row.alternative_names))}:
            _put(accounts.by_name, name, hit)
        accounts.by_id[row.id] = hit
    return accounts
