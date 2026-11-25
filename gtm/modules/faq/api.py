"""Settings → FAQs."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.faq import model_settings, service
from gtm.modules.faq.service import FaqAsk, FaqIn, FaqMerge, FaqPage
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/faqs", tags=["faqs"])
router.include_router(model_settings.router)  # fixed path first, so /faqs/{faq_id} never swallows it


@router.get("", response_model=FaqPage)
async def get_faqs(session: DbSession, actor: CurrentActor) -> FaqPage:
    return await service.page(session, actor)


@router.post("", response_model=FaqPage, status_code=status.HTTP_201_CREATED)
async def add_faq(body: FaqIn, session: DbSession, actor: CurrentActor) -> FaqPage:
    return await service.add(session, actor, body, utc_now_naive())


@router.put("/{faq_id}", response_model=FaqPage)
async def edit_faq(faq_id: uuid.UUID, body: FaqIn, session: DbSession, actor: CurrentActor) -> FaqPage:
    return await service.edit(session, actor, faq_id, body, utc_now_naive())


@router.delete("/{faq_id}", response_model=FaqPage)
async def archive_faq(faq_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FaqPage:
    """Archived, not deleted: it stops going to agents."""
    return await service.archive(session, actor, faq_id, utc_now_naive())


@router.post("/suggestions/{suggestion_id}/accept", response_model=FaqPage)
async def accept_suggestion(suggestion_id: uuid.UUID, body: FaqIn, session: DbSession, actor: CurrentActor) -> FaqPage:
    """Accept, or edit then accept: it moves into Approved with the wording the admin sends, and is deleted."""
    return await service.accept(session, actor, suggestion_id, body, utc_now_naive())


@router.post("/suggestions/{suggestion_id}/dismiss", response_model=FaqPage)
async def dismiss_suggestion(suggestion_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FaqPage:
    return await service.dismiss(session, actor, suggestion_id, utc_now_naive())


@router.post("/suggestions/{suggestion_id}/restore", response_model=FaqPage)
async def restore_suggestion(suggestion_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FaqPage:
    """Puts an ignored suggestion back in Suggestions."""
    return await service.restore(session, actor, suggestion_id)


@router.post("/suggestions/{suggestion_id}/merge", response_model=FaqPage)
async def merge_suggestion(suggestion_id: uuid.UUID, body: FaqMerge, session: DbSession, actor: CurrentActor) -> FaqPage:
    """Fold it into an FAQ that already exists, with the merged answer the admin sends."""
    return await service.merge(session, actor, suggestion_id, body, utc_now_naive())


@router.post("/suggest", status_code=status.HTTP_204_NO_CONTENT)
async def suggest_question(body: FaqAsk, session: DbSession, actor: CurrentActor) -> None:
    """A rep sends a question no FAQ covered to Suggestions."""
    await service.ask(session, actor, body, utc_now_naive())
