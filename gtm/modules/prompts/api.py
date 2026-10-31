"""Settings → Prompts: how the team wants its emails and LinkedIn notes written."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.prompts import service
from gtm.modules.prompts.schemas import PromptChange, PromptsOverview
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/prompts", tags=["prompts"])


@router.get("", response_model=PromptsOverview)
async def get_prompts(session: DbSession, actor: CurrentActor) -> PromptsOverview:
    return await service.overview(session, actor)


@router.put("/{key}", response_model=PromptsOverview)
async def save_prompt(key: str, body: PromptChange, session: DbSession, actor: CurrentActor) -> PromptsOverview:
    return await service.save(session, actor, key, body, utc_now_naive())


@router.delete("/{key}", response_model=PromptsOverview)
async def reset_prompt(key: str, session: DbSession, actor: CurrentActor) -> PromptsOverview:
    """Back to how it started, samples and all."""
    return await service.reset(session, actor, key)
