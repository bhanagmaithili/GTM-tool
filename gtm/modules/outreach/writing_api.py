"""Settings → Writing rules."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.outreach import writing_store
from gtm.modules.outreach.writing_store import WritingRulesChange, WritingRulesView
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/outreach/writing-rules", tags=["outreach"])


@router.get("", response_model=WritingRulesView)
async def get_writing_rules(session: DbSession, actor: CurrentActor) -> WritingRulesView:
    return await writing_store.view(session, actor, utc_now_naive())


@router.put("", response_model=WritingRulesView)
async def save_writing_rules(body: WritingRulesChange, session: DbSession, actor: CurrentActor) -> WritingRulesView:
    """The banned list, the word caps and the retry switch. Admin only."""
    return await writing_store.save(session, actor, body, utc_now_naive())
