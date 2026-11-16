"""Who works a prospect: its AE and SDR, and who may add it to a sequence, override a blocker on it, or send as it."""
from __future__ import annotations

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from sqlalchemy import String, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import workspace

_partner_rows = table("company_workspace", column("company_id", UUID), column("workspace", String), column("ae_id", UUID), column("sdr_id", UUID))

@dataclass(frozen=True)
class Owners:
    """Who works a prospect or account in a workspace: an AE and an SDR."""

    assigned_to_id: uuid.UUID | None = None
    sdr_id: uuid.UUID | None = None


NOBODY = Owners()


async def partner_owners(session: AsyncSession, account_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, Owners]:
    """Each company's partner AE and SDR (``company_workspace``)."""
    if not account_ids:
        return {}
    rows = await session.execute(select(_partner_rows.c.company_id, _partner_rows.c.ae_id, _partner_rows.c.sdr_id).where(_partner_rows.c.company_id.in_(list(account_ids)), _partner_rows.c.workspace == workspace.PARTNER))
    return {row.company_id: Owners(row.ae_id, row.sdr_id) for row in rows}


async def owners_here(session: AsyncSession, contact: Any, account: Any) -> tuple[Any, Any]:
    """What the owner rules below read for a prospect and its account in the workspace the session works in. In Sales,
    their own AE and SDR; in Partnerships, the company's partner AE and SDR, as a contact's own are Sales' (46.4)."""
    here = workspace.current(session)
    if here == workspace.SALES:
        return contact, account
    if here != workspace.PARTNER:
        return NOBODY, NOBODY  # Marketing owns programs, not contacts (D5): nobody's contact is its to send as
    found = (await partner_owners(session, [contact.company_id])).get(contact.company_id) if contact.company_id else None
    return NOBODY, found or NOBODY


def may_enroll(actor_id: uuid.UUID, is_admin: bool, contact: ProspectRecord, account: AccountRecord | None) -> bool:
    """Admins, or the prospect's or its account's AE or SDR: enrolling changes the prospect's outreach."""
    owners = {contact.assigned_to_id, contact.sdr_id, *((account.assigned_to_id, account.sdr_id) if account else ())}
    return is_admin or actor_id in owners


def may_override(actor_id: uuid.UUID, is_admin: bool, role: str | None, contact: ProspectRecord, account: AccountRecord | None) -> bool:
    """Admins, an AE on the prospect or its account, or its SDR: it's their judgement (Rakesh, 5 Nov 2026). The slot has to match the role,
    so an SDR sitting in the AE's slot can't, nor an AE in the SDR's."""
    return is_admin or (role == "ae" and actor_id in {contact.assigned_to_id, account.assigned_to_id if account else None}) or (
        role == "sdr" and actor_id in {contact.sdr_id, account.sdr_id if account else None})


def owners_of(contact: ProspectRecord, account: AccountRecord | None) -> list[uuid.UUID]:
    """Who works this prospect, SDR first: the default sender when a manager enrolls someone else's prospect."""
    ordered = [contact.sdr_id, contact.assigned_to_id, *((account.sdr_id, account.assigned_to_id) if account else ())]
    return [owner for owner in dict.fromkeys(ordered) if owner]


OWN_MAILBOX = "Assign an SDR or AE to this prospect first: otherwise the email would go out from your own mailbox."
OWN_MAILBOX_OWNED = "This would go out from your own mailbox, and you don't work them. Send it as their SDR or AE instead."


def sender_for(actor_id: uuid.UUID, is_admin: bool, send_as: str | None, contact: ProspectRecord, account: AccountRecord | None) -> uuid.UUID:
    """Whose mailbox sends: the actor's own, or each prospect's SDR or AE with "owner", which is also an admin's default
    for people they don't work themselves (so replies and the call and LinkedIn tasks reach whoever works them)."""
    owners = owners_of(contact, account)
    if send_as == "owner" or (send_as is None and is_admin and actor_id not in owners):
        return next(iter(owners), actor_id)
    return actor_id
