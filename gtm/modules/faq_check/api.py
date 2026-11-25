"""The daily FAQ check a rep answers before going on."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.faq_check import service
from gtm.modules.faq_check.schemas import FaqCheckAnswers, FaqCheckResult, FaqCheckToday
from gtm.platform import ai
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/faq-check", tags=["faq-check"])


@router.get("/today", response_model=FaqCheckToday)
async def get_faq_check_today(session: DbSession, actor: CurrentActor) -> FaqCheckToday:
    """The two approved FAQs this rep answers now, or not due (answered in the last 24 hours, not an AE or SDR, or none approved)."""
    return await service.today(session, actor)


@router.post("/{check_id}/answer", response_model=FaqCheckResult)
async def answer_faq_check(check_id: uuid.UUID, body: FaqCheckAnswers, session: DbSession, actor: CurrentActor, claude: ai.Claude) -> FaqCheckResult:
    """Marks their answers by meaning against the approved ones: a percentage, what they got wrong or left out, and the correct answer beside theirs."""
    return await service.answer(session, claude, actor, check_id, body)
