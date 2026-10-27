from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.identity import UserRecord
from gtm.platform.pagination import Page, Paging
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

router = APIRouter(prefix="/prospects", tags=["prospects"])


class ProspectListItem(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    email: str | None
    phone: str | None
    linkedin_url: str | None
    persona: str | None
    seniority: str | None
    account_status: str | None
    sequence_status: str | None
    call_disposition: str | None
    owner: PersonRef | None
    sdr: PersonRef | None
    last_touch_at: UtcDatetime | None
    created_at: UtcDatetime


def _person(user: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=user.id, name=user.name) if user else None


@router.get("", response_model=Page[ProspectListItem])
async def list_prospects(session: DbSession, _actor: CurrentActor, paging: Paging, account_id: uuid.UUID):
    p = ProspectRecord
    owner, sdr = aliased(UserRecord), aliased(UserRecord)
    base = select(p).where(p.company_id == account_id)
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    last_touch = func.greatest(p.call_last_at, p.linkedin_last_at, p.email_last_opened_at)
    rows = await session.execute(
        base.add_columns(owner, sdr, last_touch)
        .outerjoin(owner, owner.id == p.assigned_to_id)
        .outerjoin(sdr, sdr.id == p.sdr_id)
        .order_by(last_touch.desc().nulls_last(), func.lower(p.first_name), p.id)
        .limit(paging.limit)
        .offset(paging.offset)
    )
    items = [
        ProspectListItem(
            id=prospect.id,
            name=f"{prospect.first_name} {prospect.last_name}".strip(),
            title=prospect.title,
            email=prospect.email,
            phone=prospect.phone,
            linkedin_url=prospect.linkedin_url,
            persona=prospect.persona,
            seniority=prospect.seniority,
            account_status=prospect.account_status,
            sequence_status=prospect.sequence_status,
            call_disposition=prospect.call_disposition,
            owner=_person(owner_user),
            sdr=_person(sdr_user),
            last_touch_at=touched,
            created_at=prospect.created_at,
        )
        for prospect, owner_user, sdr_user, touched in rows.all()
    ]
    return Page(items=items, total=int(total or 0), limit=paging.limit, offset=paging.offset)
