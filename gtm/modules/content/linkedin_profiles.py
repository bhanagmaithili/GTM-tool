"""LinkedIn by hand: where each founder's (and the company's) LinkedIn profile is, so an approved post can open the right one. The CRM posts nothing and calls LinkedIn never.

An admin saves the addresses once. Everyone in Marketing reads them. They are plain public addresses, kept with the other Marketing content settings.
"""
from __future__ import annotations

import uuid
from urllib.parse import urlparse

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.content import service
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

router = APIRouter(tags=["content"])  # included by gtm.modules.content.tool_publish_api, before the /{piece_id} routes
KEY = "content_linkedin_profiles"
MAX_PEOPLE = 20


class ProfileIn(BaseModel):
    user_id: uuid.UUID
    url: str = Field(max_length=300)


class LinkedinProfilesIn(BaseModel):
    company: str | None = Field(None, max_length=300, description="The company page's address. Empty clears it.")
    people: list[ProfileIn] = Field(default_factory=list, max_length=MAX_PEOPLE, description="Each person's own profile address; this replaces the whole list.")


class ProfileOut(BaseModel):
    user_id: uuid.UUID
    name: str | None
    url: str


class LinkedinProfiles(BaseModel):
    company: str | None
    people: list[ProfileOut]


def _clean(url: str | None, what: str) -> str | None:
    text = (url or "").strip()
    if not text:
        return None
    parts = urlparse(text)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not (host == "linkedin.com" or host.endswith(".linkedin.com")):
        raise Unprocessable(f"{what} must be a LinkedIn address starting with https://www.linkedin.com/.")
    return text


async def _view(session: DbSession) -> LinkedinProfiles:
    stored = dict(((await load_settings(session)).event_sweeps or {}).get(KEY) or {})
    people = dict(stored.get("people") or {})
    names = {u.id: u.name for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_([uuid.UUID(k) for k in people])))).all()} if people else {}
    return LinkedinProfiles(company=stored.get("company"), people=[ProfileOut(user_id=uuid.UUID(k), name=names.get(uuid.UUID(k)), url=v) for k, v in people.items()])


@router.get("/linkedin-profiles", response_model=LinkedinProfiles)
async def get_content_linkedin_profiles(session: DbSession, actor: CurrentActor) -> LinkedinProfiles:
    """The LinkedIn addresses an approved post opens: the company page and each founder's own profile."""
    service.require_marketing(actor)
    return await _view(session)


@router.put("/linkedin-profiles", response_model=LinkedinProfiles)
async def change_content_linkedin_profiles(body: LinkedinProfilesIn, session: DbSession, actor: CurrentActor) -> LinkedinProfiles:
    """Admins only: save the company page and each founder's profile address. Replaces what was saved."""
    service.require_marketing(actor)
    service.need(actor.is_admin, "Only an admin saves the LinkedIn addresses.")
    company = _clean(body.company, "The company page")
    people: dict[str, str] = {}
    for one in body.people:
        if await session.scalar(select(UserRecord.id).where(UserRecord.id == one.user_id, UserRecord.is_active.is_(True))) is None:
            raise Unprocessable("A profile must belong to an active teammate.")
        address = _clean(one.url, "A profile")
        if address:
            people[str(one.user_id)] = address
    row = await load_settings(session)
    stored = dict(row.event_sweeps or {})
    stored[KEY] = {"company": company, "people": people}
    row.event_sweeps = stored
    await session.commit()
    return await _view(session)
