"""The admin spend-cap row on the Channel types screen (marketing admins only). Reads and writes the one settings key ``content_agent_spend_cap``; nothing is sent, posted or spent."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.marketing_plan import spend_cap
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.spend_cap import SpendCap, SpendCapBody
from gtm.platform.types import utc_now_naive
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/marketing/workflows/spend-cap", tags=["marketing workflows"])


@router.get("", response_model=SpendCap)
async def workflow_spend_cap(session: DbSession, actor: MarketingAdmin) -> SpendCap:
    """The daily budget for real agent runs from new-flow channels (default 0: none allowed), what one run is counted at, and what is counted today."""
    return await spend_cap.read(session, utc_now_naive())


@router.put("", response_model=SpendCap)
async def workflow_save_spend_cap(body: SpendCapBody, session: DbSession, actor: MarketingAdmin) -> SpendCap:
    """Set the daily cap in US dollars: a number from 0 to 10,000, otherwise 422 with the reason. A cap above 0 is the CEO's to set (403 for anyone else); 0 and Reset are for any marketing admin. The in-CRM stub agent is never counted or refused."""
    if body.cap_usd > 0 and actor.role != "ceo":  # a cap above 0 lets a real agent run, and that is the CEO's call, the same rule as switching a channel on (access.marketing_ceo): a named marketing admin may still read it, set it to 0 and reset it
        raise Forbidden("Only the CEO can allow real agent spend.")
    row = await spend_cap.save(session, body, utc_now_naive())
    await session.commit()
    return row


@router.delete("", response_model=SpendCap)
async def workflow_reset_spend_cap(session: DbSession, actor: MarketingAdmin) -> SpendCap:
    """Reset to default: the cap goes back to 0, so no real agent runs from a new-flow channel."""
    row = await spend_cap.reset(session, utc_now_naive())
    await session.commit()
    return row
