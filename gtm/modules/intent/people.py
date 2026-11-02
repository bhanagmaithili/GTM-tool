"""The key people at an account (spec 14.1): who Studio is told about, and who an AE's extension saves to Sales Navigator."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import String, column, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals.models import DealContactRecord
from gtm.modules.intent.vocabulary import KEY_PEOPLE, KEY_PEOPLE_AT_LEAST
from gtm.modules.prospects.models import ProspectRecord

_SENIOR = re.compile(r"\b(vp|svp|evp|vice president|head|director|chief)\b", re.IGNORECASE)
_RELEVANT = re.compile(r"professional services|implementation|delivery|onboarding|customer success|services|operations", re.IGNORECASE)
_activities = table("activities", column("contact_id", UUID), column("source", String), column("type", String), column("metadata", JSONB))
ALERT_CONTACTS = 3


@dataclass(frozen=True)
class KeyPerson:
    id: uuid.UUID
    name: str
    title: str | None
    linkedin_url: str

    def for_studio(self) -> dict[str, Any]:
        return {"name": self.name, "title": self.title, "linkedin_url": self.linkedin_url}


def _is_key_title(title: str | None) -> bool:
    return bool(title and _SENIOR.search(title) and _RELEVANT.search(title))


async def _engaged(session: AsyncSession, prospect_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Who has met or replied to us."""
    return set((await session.scalars(
        select(_activities.c.contact_id).where(
            _activities.c.contact_id.in_(prospect_ids),
            or_(_activities.c.source == "email_reply", _activities.c.metadata["event_type"].astext == "reply_received", _activities.c.metadata["event"].astext == "replied", _activities.c.type == "meeting"),
        )
    )).all()) if prospect_ids else set()  # fmt: skip


async def who_to_contact(session: AsyncSession, company_id: uuid.UUID, deal_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    """For an alert that names nobody: who we've already talked to, senior people in the teams we sell to, then the deal's stakeholders, with how to reach them. Nobody else, so it never names someone at random, and never anyone marked do not contact."""
    people = (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == company_id, ProspectRecord.do_not_contact.is_not(True), or_(ProspectRecord.email.is_not(None), ProspectRecord.phone.is_not(None), ProspectRecord.linkedin_url.is_not(None))))).all()
    engaged = await _engaged(session, [person.id for person in people])
    on_deal = set((await session.scalars(select(DealContactRecord.contact_id).where(DealContactRecord.deal_id == deal_id))).all()) if deal_id else set()
    chosen = sorted((person for person in people if person.id in engaged or person.id in on_deal or _is_key_title(person.title)), key=lambda person: (person.id not in engaged, not _is_key_title(person.title)))
    return [
        {"name": person.name or person.email, "title": person.title, "phone": person.phone, "email": person.email, "linkedin_url": person.linkedin_url}
        for person in chosen[:ALERT_CONTACTS]
    ]  # fmt: skip


async def key_people(session: AsyncSession, company_ids: set[uuid.UUID]) -> dict[uuid.UUID, list[KeyPerson]]:
    """Three to five people with a LinkedIn address: those who've met or replied to us, then senior people in the teams we sell to.

    Anyone else only makes up the number to three, because a place on an AE's Sales Navigator list is worth having.
    """
    people = list((await session.execute(
        select(ProspectRecord.id, ProspectRecord.company_id, ProspectRecord.first_name, ProspectRecord.last_name, ProspectRecord.title, ProspectRecord.linkedin_url)
        .where(ProspectRecord.company_id.in_(company_ids), ProspectRecord.linkedin_url.is_not(None), ProspectRecord.linkedin_url != "")
    )).all())  # fmt: skip
    engaged = await _engaged(session, [person.id for person in people])
    grouped: dict[uuid.UUID, list[Any]] = {}
    for person in people:
        grouped.setdefault(person.company_id, []).append(person)

    def rank(person: Any) -> int:
        return 0 if person.id in engaged else 1 if _is_key_title(person.title) else 2

    found: dict[uuid.UUID, list[KeyPerson]] = {}
    for company_id, candidates in grouped.items():
        ranked = sorted(candidates, key=rank)
        wanted = [person for person in ranked if rank(person) < 2][:KEY_PEOPLE]
        chosen = wanted if len(wanted) >= KEY_PEOPLE_AT_LEAST else ranked[:KEY_PEOPLE_AT_LEAST]
        found[company_id] = [KeyPerson(person.id, " ".join(part for part in (person.first_name, person.last_name) if part), person.title, person.linkedin_url) for person in chosen]
    return found
