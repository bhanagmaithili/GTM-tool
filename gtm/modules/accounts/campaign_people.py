"""What selected accounts hold for a campaign: their people to add, and whether anything is running to pause (13 Nov 2026)."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field
from sqlalchemy import column, exists, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import gone
from gtm.modules.prospects.designation import clause as designation_clause


MAX_ADD = 500
MAX_ACCOUNTS = 5000

_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("title"))
_enrollments = table("enrollments", column("contact_id", UUID), column("status"))


class CampaignPeopleIn(BaseModel):
    account_ids: list[uuid.UUID] = Field(max_length=MAX_ACCOUNTS)
    only_free: bool = Field(default=False, description="Leave out anyone who is or ever was in a sequence.")
    designation: list[str] = Field(default=[], description="Only people whose job title is one of these (any case).")
    designation_contains: str | None = Field(default=None, max_length=100, description="Only people whose title has these words.")


class CampaignPeople(BaseModel):
    prospect_ids: list[uuid.UUID] = Field(description=f"Up to {MAX_ADD + 1} of them, so a caller can tell it is over the {MAX_ADD} an add takes.")
    people: int = Field(description="Everyone at these accounts who would be offered.")
    accounts: int
    accounts_without_people: int
    running: int = Field(description="Enrollments on these accounts' people that are running right now: what Pause campaigns would stop.")


async def campaign_people(session: AsyncSession, body: CampaignPeopleIn) -> CampaignPeople:
    ids = list(dict.fromkeys(body.account_ids))
    where = [_contacts.c.company_id.in_(ids), _contacts.c.company_id.not_in(gone.accounts())]
    if (title := designation_clause(_contacts.c.title, body.designation, body.designation_contains)) is not None:
        where.append(title)
    if body.only_free:
        where.append(~exists().where(_enrollments.c.contact_id == _contacts.c.id))
    people = select(_contacts.c.id, _contacts.c.company_id).where(*where).subquery()
    shown = list((await session.scalars(select(people.c.id).order_by(people.c.company_id, people.c.id).limit(MAX_ADD + 1))).all())
    total, with_people = (await session.execute(select(func.count(), func.count(func.distinct(people.c.company_id))).select_from(people))).one()
    running = await session.scalar(
        select(func.count()).select_from(_enrollments).join(_contacts, _contacts.c.id == _enrollments.c.contact_id).where(_contacts.c.company_id.in_(ids), _enrollments.c.status == "active")
    )
    return CampaignPeople(prospect_ids=shown, people=total, accounts=len(ids), accounts_without_people=len(ids) - with_people, running=running or 0)
