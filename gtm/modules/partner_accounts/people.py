"""A partner account's people and what happened with them (spec 46.8: the same flows, in Partnerships), read-only."""
from __future__ import annotations

import uuid

from sqlalchemy import String, Text, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.partner_accounts.schemas import PartnerActivityLine, PartnerContact
from gtm.modules.prospects.models import ProspectRecord

_activities = table("activities", column("contact_id", UUID), column("type", String), column("content", Text), column("created_at"), column("subject", String))
SHOWN = 25


async def people(session: AsyncSession, company_id: uuid.UUID) -> list[PartnerContact]:
    rows = (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == company_id).order_by(func.lower(ProspectRecord.first_name), ProspectRecord.id).limit(100))).all()
    return [PartnerContact(id=row.id, name=row.name or "No name", title=row.title, status=row.prospect_status, linkedin_status=row.linkedin_status, last_contact_at=row.linkedin_last_at) for row in rows]


async def activity(session: AsyncSession, company_id: uuid.UUID) -> list[PartnerActivityLine]:
    """The latest touches with the account's people, newest first."""
    rows = (await session.execute(
        select(_activities.c.type, _activities.c.content, _activities.c.created_at, ProspectRecord.first_name, ProspectRecord.last_name)
        .join(ProspectRecord, ProspectRecord.id == _activities.c.contact_id).where(ProspectRecord.company_id == company_id).order_by(_activities.c.created_at.desc()).limit(SHOWN)
    )).all()  # fmt: skip
    lines = []
    for kind, content, at, first, last in rows:
        words = " ".join((content or "").split())
        lines.append(PartnerActivityLine(at=at, kind=kind, person=f"{first or ''} {last or ''}".strip() or None, summary=(words[:240] + ("…" if len(words) > 240 else "")) or kind.replace("_", " ")))
    return lines


