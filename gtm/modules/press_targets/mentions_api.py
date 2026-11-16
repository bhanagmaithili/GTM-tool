"""B21-3: the monthly analyst and press mentions entry. Marketing only (the press-target check); anyone else gets 403. Nothing here sends."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from gtm.modules.press_targets import mentions as svc
from gtm.modules.press_targets import service
from gtm.modules.press_targets.mentions import ListedMention, MentionsBody, MentionsSaveResult, MonthlyMentions
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/press-targets", tags=["press-targets"])


class LinkBody(BaseModel):
    target_id: uuid.UUID | None = None


@router.get("/mentions", response_model=MonthlyMentions)
async def monthly_mentions(session: DbSession, actor: CurrentActor, month: Annotated[str | None, Query(description="YYYY-MM; the current month when not given.")] = None) -> MonthlyMentions:
    """The month's analyst and press counts (and where each came from), the note and the listed outlet and link rows."""
    service.require_marketing(actor)
    return await svc.monthly_mentions(session, month or utc_now_naive().strftime("%Y-%m"))


@router.put("/mentions", response_model=MentionsSaveResult)
async def save_mentions(body: MentionsBody, session: DbSession, actor: CurrentActor) -> MentionsSaveResult:
    """Type in the month's counts (source 'manual', as of the 1st) and up to 10 listed mentions. A count a synced value already fills is left alone and reported; a typed count can be edited and the edit is journaled with who. Future months are refused."""
    service.require_marketing(actor)
    saved, skipped, added, dup = await svc.save(session, actor.user_id, body)
    await session.commit()
    return MentionsSaveResult(saved=saved, skipped_synced=skipped, listed_added=added, listed_skipped=dup, mentions=await svc.monthly_mentions(session, body.month))


@router.put("/mentions/{mention_id}/target", response_model=ListedMention)
async def link_mention(mention_id: uuid.UUID, body: LinkBody, session: DbSession, actor: CurrentActor) -> ListedMention:
    """A person links a listed mention to a press target (or clears the link with target_id null). The match is only a suggestion; this is the confirmation."""
    service.require_marketing(actor)
    row = await svc.link(session, actor.user_id, mention_id, body.target_id)
    await session.commit()
    month = row.month.strftime("%Y-%m")
    return next(m for m in (await svc.monthly_mentions(session, month)).listed if m.id == row.id)


@router.get("/{target_id}/mentions", response_model=list[ListedMention])
async def target_mentions(target_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[ListedMention]:
    """Mentions a person linked to this target, newest month first."""
    service.require_marketing(actor)
    await service.get(session, target_id)
    return await svc.for_target(session, target_id)
