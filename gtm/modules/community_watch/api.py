"""Settings > Marketing > Community watch list: the places the community scout reads. Marketing reads it; admins and the head of marketing change it. Nothing is posted or sent."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.community_watch import answer_check, service
from gtm.modules.community_watch.models import CommunityWatchRecord as Watch
from gtm.modules.community_watch.schemas import AnswerCounts, CommunityWatchChange, CommunityWatchCreate, CommunityWatchList
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/community-watch", tags=["community"])


def _tidy(value: str | None) -> str | None:
    return (value or "").strip() or None


async def _name_free(session, name: str, own: uuid.UUID | None = None) -> None:
    other = await session.scalar(select(Watch.id).where(Watch.name == name))
    if other is not None and other != own:
        raise Conflict("A community with that name is already on the list.")


@router.get("", response_model=CommunityWatchList)
async def list_watch(session: DbSession, actor: CurrentActor) -> CommunityWatchList:
    """The community watch list, active ones first."""
    service.require_read(actor)
    return await service.view(session, actor)


@router.get("/answer-counts", response_model=AnswerCounts)
async def get_answer_counts(session: DbSession, actor: CurrentActor, weeks: Annotated[int, Query(ge=1, le=26)] = 8) -> AnswerCounts:
    """Answered community cards per week, with how many were verified live by the check. This week first."""
    service.require_read(actor)
    return await answer_check.weekly_counts(session, weeks)


@router.post("", response_model=CommunityWatchList, status_code=201)
async def add_watch(body: CommunityWatchCreate, session: DbSession, actor: CurrentActor) -> CommunityWatchList:
    service.require_write(actor)
    name = _tidy(body.name)
    if not name:
        raise Unprocessable("Give the community a name.")
    await _name_free(session, name)
    if body.answerer_user_id:
        await service.need_answerer(session, body.answerer_user_id)
    now = utc_now_naive()
    session.add(Watch(name=name, kind=body.kind, url=service.link(body.url), keywords=_tidy(body.keywords), answerer_role=body.answerer_role, answerer_user_id=body.answerer_user_id,
                      active=body.active, created_by_id=actor.user_id, created_at=now, updated_at=now))  # fmt: skip
    await session.commit()
    return await service.view(session, actor)


@router.patch("/{watch_id}", response_model=CommunityWatchList)
async def change_watch(watch_id: uuid.UUID, body: CommunityWatchChange, session: DbSession, actor: CurrentActor) -> CommunityWatchList:
    service.require_write(actor)
    row = await service.get(session, watch_id)
    sent = body.model_dump(exclude_unset=True)
    if "name" in sent:
        name = _tidy(sent["name"])
        if not name:
            raise Unprocessable("Give the community a name.")
        await _name_free(session, name, row.id)
        row.name = name
    if "kind" in sent and sent["kind"]:
        row.kind = sent["kind"]
    if "url" in sent:
        row.url = service.link(sent["url"] or "")
    if "keywords" in sent:
        row.keywords = _tidy(sent["keywords"])
    if "answerer_role" in sent:
        row.answerer_role = sent["answerer_role"]
    if "answerer_user_id" in sent:
        if sent["answerer_user_id"]:
            await service.need_answerer(session, sent["answerer_user_id"])
        row.answerer_user_id = sent["answerer_user_id"]
    if sent.get("active") is not None:
        row.active = bool(sent["active"])
    row.updated_at = utc_now_naive()
    await session.commit()
    return await service.view(session, actor)


@router.delete("/{watch_id}", response_model=CommunityWatchList)
async def remove_watch(watch_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> CommunityWatchList:
    """Take a community off the list. Cards already made from it stay."""
    service.require_write(actor)
    await session.delete(await service.get(session, watch_id))
    await session.commit()
    return await service.view(session, actor)
