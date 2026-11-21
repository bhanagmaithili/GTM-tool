"""The admin Limits block on the Channel types screen (marketing admins only: the CEO by role, others by name). Reads and writes the one settings key ``content_contract_limits``; nothing is sent, posted or spent."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.marketing_plan import limits
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.limits import WorkflowLimit, WorkflowLimitBody
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/workflows/limits", tags=["marketing workflows"])


@router.get("", response_model=list[WorkflowLimit])
async def workflow_limits(session: DbSession, actor: MarketingAdmin) -> list[WorkflowLimit]:
    """The effective length limits (in characters) for a piece, AI answers and a community answer, with the built-in defaults and whether an admin has changed each."""
    return await limits.read(session)


@router.put("/{type_key}", response_model=list[WorkflowLimit])
async def workflow_save_limit(type_key: str, body: WorkflowLimitBody, session: DbSession, actor: MarketingAdmin) -> list[WorkflowLimit]:
    """Set one type's limits. Whole numbers, 0 or more, the minimum below the maximum, the maximum at most 1,000,000; otherwise 422 with the reason. A length outside the limits shows a warning on the piece; it never blocks."""
    rows = await limits.save(session, type_key, body)
    await session.commit()
    return rows


@router.delete("/{type_key}", response_model=list[WorkflowLimit])
async def workflow_reset_limit(type_key: str, session: DbSession, actor: MarketingAdmin) -> list[WorkflowLimit]:
    """Reset to default: remove this type's override."""
    rows = await limits.reset(session, type_key)
    await session.commit()
    return rows
