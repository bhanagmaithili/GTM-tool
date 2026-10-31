"""Settings → Prompts: how the team wants its emails and LinkedIn notes written."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.prompts import flowcharts, service, versions
from gtm.modules.prompts.schemas import PromptChange, PromptsOverview
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/prompts", tags=["prompts"])


@router.get("", response_model=PromptsOverview)
async def get_prompts(session: DbSession, actor: CurrentActor) -> PromptsOverview:
    return await service.overview(session, actor)


@router.get("/flowcharts", response_model=flowcharts.FlowchartList)
async def get_prompt_flowcharts(actor: CurrentActor) -> flowcharts.FlowchartList:
    """The two deal-cycle flowcharts as pictures, drawn by the server's mermaid-cli."""
    return await flowcharts.images()


@router.get("/library", response_model=versions.PromptLibrary)
async def get_prompt_library(session: DbSession, actor: CurrentActor) -> versions.PromptLibrary:
    """Every prompt with its versions and how each did (spec 33.9)."""
    library = await versions.library(session, actor)
    await session.commit()
    return library


@router.post("/library/{key}/versions", response_model=versions.PromptLibrary)
async def save_prompt_version(key: str, body: versions.NewVersion, session: DbSession, actor: CurrentActor) -> versions.PromptLibrary:
    return await versions.save_version(session, actor, key, body, utc_now_naive())


@router.post("/library/{key}/versions/{version}/activate", response_model=versions.PromptLibrary)
async def activate_prompt_version(key: str, version: int, session: DbSession, actor: CurrentActor) -> versions.PromptLibrary:
    return await versions.activate(session, actor, key, version, utc_now_naive())


@router.put("/{key}", response_model=PromptsOverview)
async def save_prompt(key: str, body: PromptChange, session: DbSession, actor: CurrentActor) -> PromptsOverview:
    return await service.save(session, actor, key, body, utc_now_naive())


@router.delete("/{key}", response_model=PromptsOverview)
async def reset_prompt(key: str, session: DbSession, actor: CurrentActor) -> PromptsOverview:
    """Back to how it started, samples and all."""
    return await service.reset(session, actor, key)
