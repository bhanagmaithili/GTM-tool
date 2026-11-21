"""Marketing > Workflows > Connections. Read-only; marketing admins only (the CEO, and anyone given the capability by name). There is no write route here."""

from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.marketing_connections import service
from gtm.modules.marketing_connections.schemas import ConnectionList
from gtm.modules.tool_sync.access import ToolAdmin
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/workflows/connections", tags=["marketing connections"])


@router.get("", response_model=ConnectionList)
async def list_marketing_connections(session: DbSession, actor: ToolAdmin) -> ConnectionList:
    """Every research source, destination and ad platform with its status (connected, needs sign-in, not connected), the connected account, the last sync and the channels that use it. Reads only; no secret is returned."""
    return await service.listing(session)
