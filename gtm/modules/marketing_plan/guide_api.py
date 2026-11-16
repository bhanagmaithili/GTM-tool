"""How it feeds: read by marketing admins, edited by them without a release."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.marketing_plan import guide
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.guide_schemas import Guide, GuideChange
from gtm.platform.db import DbSession

router = APIRouter()


@router.get("/guide", response_model=Guide)
async def control_guide(session: DbSession, actor: MarketingAdmin) -> Guide:
    """The How it feeds blocks (shipped defaults until edited) and who owns what, live from the plan."""
    return await guide.read(session)


@router.put("/guide/{block}", response_model=Guide)
async def control_change_guide(block: str, body: GuideChange, session: DbSession, actor: MarketingAdmin) -> Guide:
    """Replace the rows of one block. Marketing admins only; the page keeps the change without a release."""
    return await guide.write(session, actor.user_id, block, body.rows)
