"""Settings > Sales process > Excluded companies: list, add and remove (admins). Adding writes one row and touches nothing else; people are rejected only by the Data tool."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.accounts import excluded
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/excluded-companies", tags=["accounts"])


class ExcludedView(BaseModel):
    id: uuid.UUID
    domain: str
    name: str
    code: str
    code_label: str
    reason: str | None
    company_id: uuid.UUID | None
    in_crm: bool
    people_open: int = Field(description="People at the account not rejected yet (rejected by the Data tool, never by this screen).")
    added_by: str | None
    added_at: datetime
    removed_at: datetime | None = None
    removed_by: str | None = None


class ExcludedList(BaseModel):
    live: list[ExcludedView]
    history: list[ExcludedView]


class ExcludedIn(BaseModel):
    domain: str = Field(min_length=3, max_length=200)
    code: str
    reason: str | None = Field(default=None, max_length=500)
    name: str | None = Field(default=None, max_length=200)


class ExcludedAddMany(BaseModel):
    items: list[ExcludedIn] = Field(min_length=1, max_length=200)


class ExcludedAdded(BaseModel):
    added: list[str]
    skipped: list[str] = []


class ExcludedRemoved(BaseModel):
    people_restored: int


def _admin(actor: CurrentActor) -> None:
    if actor.impersonated_by or not actor.is_admin:
        raise Forbidden("Excluded companies are for admins.")


async def _views(session: DbSession, rows: list[excluded.ExcludedRecord]) -> list[ExcludedView]:
    from gtm.platform.identity import UserRecord

    names = dict((await session.execute(select(UserRecord.id, UserRecord.name))).tuples().all())
    out = []
    for row in rows:
        open_people = len(await excluded.people(session, row))
        out.append(ExcludedView(id=row.id, domain=row.domain, name=row.name, code=row.code, code_label=excluded.word(row.code), reason=row.reason, company_id=row.company_id, in_crm=row.company_id is not None, people_open=open_people,
                                added_by=names.get(row.created_by_id), added_at=row.created_at, removed_at=row.removed_at, removed_by=names.get(row.removed_by_id)))  # fmt: skip
    return out


@router.get("", response_model=ExcludedList)
async def list_excluded_companies(session: DbSession, actor: CurrentActor) -> ExcludedList:
    """Anyone who can open the Settings page may read the list; only admins change it."""
    gone = list((await session.scalars(select(excluded.ExcludedRecord).where(~excluded.live()).order_by(excluded.ExcludedRecord.removed_at.desc()).limit(50))).all())
    return ExcludedList(live=await _views(session, await excluded.rows(session)), history=await _views(session, gone))


@router.post("", response_model=ExcludedAdded)
async def add_excluded_companies(body: ExcludedAddMany, session: DbSession, actor: CurrentActor) -> ExcludedAdded:
    """One or many (a pasted list). A domain already excluded, or not a domain, is named and left out; the rest are added."""
    _admin(actor)
    now, result = utc_now_naive(), ExcludedAdded(added=[])
    for item in body.items:
        try:
            async with session.begin_nested():
                row = await excluded.add(session, actor.user_id, domain=item.domain, code=item.code, reason=item.reason, now=now, name=item.name)
            result.added.append(row.domain)
        except Exception as problem:  # a refusal in words: named, the others go on
            result.skipped.append(f"{item.domain}: {getattr(problem, 'detail', None) or problem}")
    await session.commit()
    return result


@router.delete("/{excluded_id}", response_model=ExcludedRemoved)
async def remove_excluded_company(excluded_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ExcludedRemoved:
    """Take it off. People the Data tool rejected for it come back as they were, unless someone decided them since."""
    _admin(actor)
    row = await session.scalar(select(excluded.ExcludedRecord).where(excluded.ExcludedRecord.id == excluded_id, excluded.live()))
    if row is None:
        raise NotFound("That company is not on the list.")
    restored = await excluded.remove(session, row, actor.user_id, utc_now_naive())
    from gtm.modules.outreach import fit_hold

    await fit_hold.release(session, utc_now_naive())  # held steps go back to the rep
    await session.commit()
    return ExcludedRemoved(people_restored=restored)
