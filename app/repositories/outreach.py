"""Outreach sequence repository."""
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.outreach import OutreachSequence
from app.repositories.base import BaseRepository


def latest_sequence_first(stmt):
    """Order OutreachSequence rows newest first.

    A contact can have several rows (the Instantly webhook used to insert one
    per campaign), so "the contact's sequence" means the newest one —
    scalar_one_or_none() on contact_id raised MultipleResultsFound and 500'd
    the Outreach drawer, Generate and /outreach/sequences/{contact_id}.
    """
    return stmt.order_by(OutreachSequence.created_at.desc(), OutreachSequence.id.desc())


class OutreachRepository(BaseRepository[OutreachSequence]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(OutreachSequence, session)

    async def get_by_contact(self, contact_id: UUID) -> Optional[OutreachSequence]:
        result = await self.session.execute(
            latest_sequence_first(
                select(OutreachSequence).where(OutreachSequence.contact_id == contact_id)
            ).limit(1)
        )
        return result.scalars().first()

    async def exists_for_contact(self, contact_id: UUID) -> bool:
        return await self.get_by_contact(contact_id) is not None
