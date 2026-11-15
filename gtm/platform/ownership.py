"""Whose number a meeting is (Rakesh, 14 Nov 2026): the deal's AE; with no deal, or a deal nobody owns, the account's AE; else nobody.

Attending, being invited and owning the calendar entry never give credit. One rule for the new analytics and the legacy dashboard.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import String, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import workspace


def credited_ae(deal_ae: uuid.UUID | None, account_ae: uuid.UUID | None) -> uuid.UUID | None:
    """The AE a meeting counts for, or None (shown as Unassigned)."""
    return deal_ae or account_ae


def why(deal_ae: uuid.UUID | None, account_ae: uuid.UUID | None) -> str:
    """The reason a list row shows next to the rep."""
    return "Deal's AE" if deal_ae else "Account's AE (no deal AE)" if account_ae else "Nobody owns it"


# --- Whose number a call, email, LinkedIn touch or campaign send is (Rakesh, 15 Nov 2026) --------------------------------------
#
# A touch counts for a rep only if that rep is, right now, an owner of the touch's account in the dashboard being read: the
# account's sales AE or SDR in Sales, its partner AE or SDR (company_workspace) in Partnerships. The deal's owner is never
# used. An account nobody owns, or no account at all, is Unassigned (credited to key None, and listed). An account somebody
# else owns counts for nobody on this rep's number and is not shown. Read at view time, so history recomputes when an owner changes.



_companies = table("companies", column("id", UUID), column("assigned_to_id", UUID), column("sdr_id", UUID))
_contacts = table("contacts", column("id", UUID), column("company_id", UUID))
_deals = workspace.table("deals", column("id", UUID), column("company_id", UUID))
_partner = table("company_workspace", column("company_id", UUID), column("workspace", String), column("ae_id", UUID), column("sdr_id", UUID))
_users = table("users", column("id", UUID), column("name", String), column("email", String))

NOT_HERE = "Not an account in this dashboard"


@dataclass(frozen=True)
class Credit:
    """What one touch is worth: ``counts`` False means it is nobody's (not shown); ``rep`` None with ``counts`` True is Unassigned."""

    rep: uuid.UUID | None
    counts: bool
    why: str
    account_owner: str = ""


class TouchOwners:
    """Every account's current owners in one workspace, and the account each person and deal belongs to."""

    def __init__(self, owners: dict[uuid.UUID, tuple[uuid.UUID | None, uuid.UUID | None]], here: set[uuid.UUID] | None, account_of_contact: dict[uuid.UUID, uuid.UUID | None],
                 account_of_deal: dict[uuid.UUID, uuid.UUID | None], names: dict[uuid.UUID, str], partner: bool) -> None:
        self.owners, self.here, self.contact_account, self.deal_account, self.names, self.partner = owners, here, account_of_contact, account_of_deal, names, partner

    def account_of(self, contact_id: uuid.UUID | None, deal_id: uuid.UUID | None) -> uuid.UUID | None:
        return (self.contact_account.get(contact_id) if contact_id else None) or (self.deal_account.get(deal_id) if deal_id else None)

    def owner_text(self, account: uuid.UUID | None) -> str:
        ae, sdr = self.owners.get(account, (None, None)) if account else (None, None)
        label = "Partner " if self.partner else ""
        parts = [f"{label}AE {self.names.get(ae, '?')}" if ae else "", f"{label}SDR {self.names.get(sdr, '?')}" if sdr else ""]
        return ", ".join(part for part in parts if part)

    def credit(self, rep: uuid.UUID | None, contact_id: uuid.UUID | None, deal_id: uuid.UUID | None) -> Credit:
        account = self.account_of(contact_id, deal_id)
        if account is None:
            return Credit(None, True, "No account on the person")
        if self.here is not None and account not in self.here:
            return Credit(None, False, NOT_HERE)
        ae, sdr = self.owners.get(account, (None, None))
        text = self.owner_text(account)
        label = "Partner " if self.partner else "Account's "
        if ae is None and sdr is None:
            return Credit(None, True, "Nobody owns the account", text)
        if rep is None:
            return Credit(None, True, "No rep on it", text)
        if rep == ae:
            return Credit(rep, True, f"{label}AE", text)
        if rep == sdr:
            return Credit(rep, True, f"{label}SDR", text)
        return Credit(None, False, f"Not theirs: owned by {text}", text)


async def touch_owners(session: AsyncSession) -> TouchOwners:
    """Current owners for the session's workspace. One pass over companies, people and deals; build it once per figure and hand it round."""
    partner = workspace.current(session) == workspace.PARTNER
    if partner:
        rows = (await session.execute(select(_partner.c.company_id, _partner.c.ae_id, _partner.c.sdr_id).where(_partner.c.workspace == workspace.PARTNER))).all()
        owners = {row.company_id: (row.ae_id, row.sdr_id) for row in rows}
        here: set[uuid.UUID] | None = set(owners)
    else:
        owners = {row.id: (row.assigned_to_id, row.sdr_id) for row in (await session.execute(select(_companies.c.id, _companies.c.assigned_to_id, _companies.c.sdr_id))).all()}
        from gtm.modules.accounts.partner_only import partner_only_ids  # noqa: PLC0415  (modules sit above the platform)

        only = {row[0] for row in (await session.execute(partner_only_ids())).all()}
        here = set(owners) - only
    contacts = {row.id: row.company_id for row in (await session.execute(select(_contacts.c.id, _contacts.c.company_id))).all()}
    deals = {row.id: row.company_id for row in (await session.execute(select(_deals.c.id, _deals.c.company_id))).all()}
    names = {row.id: (row.name or row.email or "?") for row in (await session.execute(select(_users.c.id, _users.c.name, _users.c.email))).all()}
    return TouchOwners(owners, here, contacts, deals, names, partner)
