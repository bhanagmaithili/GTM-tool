"""Settings > Integrations: marketing tool connections. Marketing admins only. Secret fields are write-only; nothing here returns one."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.modules.tool_sync import service
from gtm.modules.tool_sync.schemas import (
    ToolConnectionList,
    ToolConnectionView,
    ToolDryRunResult,
    ToolSwitchBody,
    ToolTestResult,
    ToolValuesBody,
)
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/marketing/tools", tags=["marketing tool connections"])


async def tool_admin(actor: CurrentActor) -> Actor:
    """Marketing admins (the CEO, and anyone given it by name), in ANY workspace. Unlike the Control panel's MarketingAdmin this does not ask for the Marketing workspace: these cards live on
    Settings > Integrations, a page that never sends the Marketing workspace header, so that check refused the CEO there and the card vanished."""
    if not is_marketing_admin(actor):
        raise Forbidden("Tool connections are for marketing admins.")
    return actor


ToolAdmin = Annotated[Actor, Depends(tool_admin)]


@router.get("", response_model=ToolConnectionList)
async def list_tool_connections(session: DbSession, actor: ToolAdmin) -> ToolConnectionList:
    """Every tool the CRM can read: its fields (secrets show only whether they are saved), the switch and when it last synced."""
    return await service.listing(session)


@router.put("/{tool}/values", response_model=ToolConnectionView)
async def save_tool_values(
    tool: str, body: ToolValuesBody, session: DbSession, actor: ToolAdmin
) -> ToolConnectionView:
    """Save the fields that were sent (blank leaves a field as it is). Secrets are sealed; refused when the CRM has no encryption key."""
    out = await service.save_values(session, tool, body.values)
    await session.commit()
    return out


@router.post("/{tool}/test", response_model=ToolTestResult)
async def test_tool_connection(tool: str, session: DbSession, actor: ToolAdmin) -> ToolTestResult:
    """One small read-only call to the tool. Writes nothing."""
    return await service.test_connection(session, tool)


@router.post("/{tool}/dry-run", response_model=ToolDryRunResult)
async def dry_run_tool(tool: str, session: DbSession, actor: ToolAdmin) -> ToolDryRunResult:
    """Read the latest period from the tool and show what would be written. Keeps nothing."""
    out = await service.dry_run(session, tool)
    await session.rollback()
    return out


@router.put("/{tool}/switch", response_model=ToolConnectionView)
async def switch_tool(tool: str, body: ToolSwitchBody, session: DbSession, actor: ToolAdmin) -> ToolConnectionView:
    """Turn the scheduled sync on or off. It cannot be turned on until every field is saved."""
    out = await service.set_enabled(session, tool, body.enabled)
    await session.commit()
    return out
