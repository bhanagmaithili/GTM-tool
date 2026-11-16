"""Advocacy asks (Marketing): who we asked for what (a review, a case study, a reference), the cool-down between asks to one customer, how each ended, and the weekly outcome report."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.advocacy import asks as service
from gtm.modules.advocacy import permissions
from gtm.modules.advocacy.models import AdvocacyAskRecord as Record
from gtm.modules.advocacy.schemas import AdvocacyAsk, AdvocacyAskCreate, AskOutcomeBody, AskEligibility, AskKind, AskReport, AskStatus
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/advocacy/asks", tags=["advocacy"])


@router.get("", response_model=list[AdvocacyAsk])
async def list_advocacy_asks(session: DbSession, actor: CurrentActor, account_id: uuid.UUID | None = None, status: AskStatus | None = None, kind: AskKind | None = None, mine: bool = False) -> list[AdvocacyAsk]:
    """Asks, newest first. 'mine' keeps only the ones you made."""
    permissions.require_marketing(actor)
    query = select(Record).order_by(Record.asked_on.desc(), Record.created_at.desc()).limit(500)
    for column, value in ((Record.account_id, account_id), (Record.status, status), (Record.kind, kind)):
        if value:
            query = query.where(column == value)
    if mine:
        query = query.where(Record.asked_by_id == actor.user_id)
    return await service.items(session, actor, list((await session.scalars(query)).all()))


@router.get("/eligibility", response_model=AskEligibility)
async def get_ask_eligibility(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> AskEligibility:
    """May this customer be asked today? If not: when it was last asked, by whom, and the first day another ask is allowed."""
    permissions.require_marketing(actor)
    return await service.eligibility(session, account_id)


@router.get("/report", response_model=AskReport)
async def get_ask_report(session: DbSession, actor: CurrentActor, weeks: Annotated[int, Query(ge=1, le=26)] = 8) -> AskReport:
    """The weekly outcome report: asks made each week and how they ended so far."""
    permissions.require_marketing(actor)
    return await service.report(session, weeks)


@router.post("", response_model=AdvocacyAsk, status_code=201)
async def create_advocacy_ask(body: AdvocacyAskCreate, session: DbSession, actor: CurrentActor) -> AdvocacyAsk:
    """Log an ask to a customer. Refused (409) inside the cool-down of the last ask to that customer, whoever made it. Nothing is sent: this records an ask you made."""
    permissions.require_marketing(actor)
    await permissions.need_customer(session, body.account_id)
    await service.need_allowed(session, body.account_id)
    now = utc_now_naive()
    ask = Record(id=uuid.uuid4(), account_id=body.account_id, kind=body.kind, status="asked", asked_by_id=actor.user_id, asked_on=service.need_past(body.asked_on or permissions.today()),
                 contact_name=permissions.tidy(body.contact_name), note=permissions.tidy(body.note), created_at=now, updated_at=now)  # fmt: skip
    session.add(ask)
    await session.commit()
    return (await service.items(session, actor, [ask]))[0]


@router.post("/{ask_id}/outcome", response_model=AdvocacyAsk)
async def record_ask_outcome(ask_id: uuid.UUID, body: AskOutcomeBody, session: DbSession, actor: CurrentActor) -> AdvocacyAsk:
    """How it ended: agreed, declined, no response, or (once agreed) done. The person who asked, or an admin."""
    permissions.require_marketing(actor)
    ask = await service.get(session, ask_id)
    service.need_may_record(actor, ask)
    service.need_move(ask, body.status)
    ask.status, ask.outcome_note, ask.outcome_on, ask.outcome_by_id, ask.updated_at = body.status, permissions.tidy(body.note), permissions.today(), actor.user_id, utc_now_naive()
    await session.commit()
    return (await service.items(session, actor, [ask]))[0]
