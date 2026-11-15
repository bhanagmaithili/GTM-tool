"""Reads the current owners behind the touch-credit rule (``gtm.platform.ownership``): lives here, not in the platform, because Sales must leave out partner-only companies."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import workspace
from gtm.platform.ownership import TouchOwners, _companies, _contacts, _deals, _partner, _users


async def touch_owners(session: AsyncSession) -> TouchOwners:
    """Current owners for the session's workspace. One pass over companies, people and deals; build it once per figure and hand it round."""
    partner = workspace.current(session) == workspace.PARTNER
    if partner:
        rows = (
            await session.execute(
                select(_partner.c.company_id, _partner.c.ae_id, _partner.c.sdr_id).where(
                    _partner.c.workspace == workspace.PARTNER
                )
            )
        ).all()
        owners = {row.company_id: (row.ae_id, row.sdr_id) for row in rows}
        here: set[uuid.UUID] | None = set(owners)
    else:
        owners = {
            row.id: (row.assigned_to_id, row.sdr_id)
            for row in (
                await session.execute(select(_companies.c.id, _companies.c.assigned_to_id, _companies.c.sdr_id))
            ).all()
        }
        from gtm.modules.accounts.partner_only import partner_only_ids  # noqa: PLC0415  (partner_only reaches reports.calls, which reads this)

        only = {row[0] for row in (await session.execute(partner_only_ids())).all()}
        here = set(owners) - only
    contacts = {
        row.id: row.company_id for row in (await session.execute(select(_contacts.c.id, _contacts.c.company_id))).all()
    }
    deals = {row.id: row.company_id for row in (await session.execute(select(_deals.c.id, _deals.c.company_id))).all()}
    names = {
        row.id: (row.name or row.email or "?")
        for row in (await session.execute(select(_users.c.id, _users.c.name, _users.c.email))).all()
    }
    return TouchOwners(owners, here, contacts, deals, names, partner)
