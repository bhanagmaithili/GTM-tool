"""What a LinkedIn step's card shows when its prospect has no address: the kept suggestion or the remembered "could not find them" (kept apart so the page can import it)."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import known_address
from gtm.modules.outreach.address_schemas import AddressHint
from gtm.modules.outreach.models import AddressSuggestionRecord

_s = AddressSuggestionRecord


async def hints_for(session: AsyncSession, contacts: list[uuid.UUID]) -> dict[uuid.UUID, AddressHint]:
    """One query for a whole page: what each prospect without an address has kept (or another record of them already holds), so every card shows the same Accept or Reject, or the remembered "could not find them"."""
    if not contacts:
        return {}
    rows = (await session.scalars(select(_s).where(_s.contact_id.in_(contacts), _s.status.in_(("open", "nofind"))).order_by(_s.created_at))).all()
    out: dict[uuid.UUID, AddressHint] = {}
    for row in rows:
        if row.status == "nofind":
            out[row.contact_id] = AddressHint(not_found=True)
        elif row.url and not out.get(row.contact_id, AddressHint()).not_found:
            out[row.contact_id] = AddressHint(suggestion_id=row.id, url=row.url, via=row.via)
    # Before anything says "no address": another record of them at the account that has one. A rep's "could not find them" still wins.
    for contact, url in (await known_address.for_contacts(session, contacts)).items():
        if not out.get(contact, AddressHint()).not_found:
            out[contact] = AddressHint(known_url=url)
    return out
