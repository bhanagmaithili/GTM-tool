"""A LinkedIn address the CRM already knows for someone whose own record has none (Rakesh, 15 Nov 2026).

The same rule as the engage profile lookup (linkedin_watch/profile_finder._known): another prospect at the same account with the same first and last name that holds a
public linkedin.com/in/ page. A deal's stakeholders are ordinary prospects, so they are covered. Read only: it never saves anything on anyone; a rep's Use it does, through the
same save as a pasted address, and that never replaces an address.
"""
from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospects.models import ProspectRecord

# A person's public page: not a Sales Navigator lead, not a member id (/in/ACo...), not a company page.
PUBLIC = re.compile(r"^(https?://)?([a-z0-9-]+\.)?linkedin\.com/in/(?!aco)[^/?#\s]+", re.IGNORECASE)


def _key(company: uuid.UUID | None, first: str | None, last: str | None) -> tuple[uuid.UUID, str] | None:
    name = f"{first or ''} {last or ''}".split()
    return (company, " ".join(name).lower()) if company and len(name) >= 2 else None


async def for_contacts(session: AsyncSession, contacts: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Contact id -> the public page another record of them holds, for those of ``contacts`` that have no address of their own. One query for the lot."""
    if not contacts:
        return {}
    mine = (await session.execute(select(ProspectRecord.id, ProspectRecord.company_id, ProspectRecord.first_name, ProspectRecord.last_name).where(ProspectRecord.id.in_(contacts), ProspectRecord.linkedin_url.is_(None) | (ProspectRecord.linkedin_url == "")))).all()
    wanted = {row.id: key for row in mine if (key := _key(row.company_id, row.first_name, row.last_name))}
    if not wanted:
        return {}
    others = (await session.execute(
        select(ProspectRecord.id, ProspectRecord.company_id, ProspectRecord.first_name, ProspectRecord.last_name, ProspectRecord.linkedin_url)
        .where(ProspectRecord.company_id.in_({key[0] for key in wanted.values()}), ProspectRecord.linkedin_url.is_not(None), ProspectRecord.id.not_in(list(wanted))).order_by(ProspectRecord.id)
    )).all()  # fmt: skip
    held: dict[tuple[uuid.UUID, str], str] = {}
    for row in others:
        key = _key(row.company_id, row.first_name, row.last_name)
        if key and PUBLIC.match(row.linkedin_url or ""):
            held.setdefault(key, row.linkedin_url)
    return {contact: held[key] for contact, key in wanted.items() if key in held}
