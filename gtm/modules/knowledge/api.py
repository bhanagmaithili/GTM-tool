"""Team knowledge: the documents Zippy works from. Everyone sees the list; admins and whoever manages the team change it."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from gtm.modules.knowledge import dataroom, retrieval, service, summary
from gtm.modules.knowledge.schemas import (
    KnowledgeBriefWrite,
    KnowledgeHit,
    KnowledgeLibrary,
    KnowledgePdfUpload,
    KnowledgeSource,
    KnowledgeSourceCreate,
    KnowledgeSourceDetail,
    KnowledgeSourceUpdate,
    KnowledgeSummaryCost,
)
from gtm.platform import ai
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


@router.get("/sources", response_model=KnowledgeLibrary)
async def list_knowledge_sources(session: DbSession, actor: CurrentActor) -> KnowledgeLibrary:
    """Every source, newest first, with how much standing brief each audience gets."""
    return await service.library(session, actor)


@router.get("/data-room", response_model=dataroom.DataRoomKnowledge)
async def get_data_room_knowledge(session: DbSession, _actor: CurrentActor) -> dataroom.DataRoomKnowledge:
    """What Zippy has read from the Data room: how many assets and files, when, and what it couldn't open."""
    return await dataroom.status(session)


@router.post("/sources", response_model=KnowledgeSource, status_code=201)
async def create_knowledge_source(body: KnowledgeSourceCreate, session: DbSession, actor: CurrentActor) -> KnowledgeSource:
    """Add pasted text (ready at once) or a Google link (pending until the legacy app fetches it: call its fetch next)."""
    return await service.create(session, actor, body)


@router.post("/sources/pdf", response_model=KnowledgeSource, status_code=201)
async def upload_knowledge_pdf(body: KnowledgePdfUpload, session: DbSession, actor: CurrentActor) -> KnowledgeSource:
    """Add a PDF: its text layer is read once, on upload."""
    return await service.create_pdf(session, actor, body)


@router.get("/sources/{source_id}", response_model=KnowledgeSourceDetail)
async def get_knowledge_source(source_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> KnowledgeSourceDetail:
    return await service.detail(session, actor, source_id)


@router.patch("/sources/{source_id}", response_model=KnowledgeSource)
async def update_knowledge_source(source_id: uuid.UUID, body: KnowledgeSourceUpdate, session: DbSession, actor: CurrentActor) -> KnowledgeSource:
    return await service.update(session, actor, source_id, body)


@router.delete("/sources/{source_id}", status_code=204)
async def delete_knowledge_source(source_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    await service.remove(session, actor, source_id)
    return Response(status_code=204)


@router.put("/sources/{source_id}/brief", response_model=KnowledgeSource)
async def set_knowledge_brief(source_id: uuid.UUID, body: KnowledgeBriefWrite, session: DbSession, actor: CurrentActor) -> KnowledgeSource:
    """Write what Zippy keeps in mind from a source by hand (free); empty goes back to the text itself when it's short."""
    return await service.set_brief(session, actor, source_id, body)


@router.get("/sources/{source_id}/summary-cost", response_model=KnowledgeSummaryCost)
async def estimate_knowledge_summary(source_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> KnowledgeSummaryCost:
    """What a Claude summary of this source would cost, before anyone pays for it."""
    return await summary.estimate(session, actor, source_id)


@router.post("/sources/{source_id}/summary", response_model=KnowledgeSource)
async def summarise_knowledge_source(source_id: uuid.UUID, session: DbSession, actor: CurrentActor, client: ai.Claude) -> KnowledgeSource:
    """Have Claude write the source's standing brief. A paid call, counted toward the person's Zippy allowance."""
    return await summary.summarise(session, actor, client, source_id)


@router.get("/search", response_model=list[KnowledgeHit])
async def search_knowledge_sources(
    session: DbSession, actor: CurrentActor, q: Annotated[str, Query(min_length=2, max_length=300)], limit: Annotated[int, Query(ge=1, le=10)] = 6
) -> list[KnowledgeHit]:  # fmt: skip
    """What Zippy would find for a question, from the sources this person's Zippy reads."""
    return await retrieval.search(session, actor, q, limit)
