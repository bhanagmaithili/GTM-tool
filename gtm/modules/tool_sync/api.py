"""Settings > Integrations: marketing tool connections. Marketing admins only. Secret fields are write-only; nothing here returns one."""

from __future__ import annotations

from fastapi import APIRouter, Query

from gtm.modules.tool_sync.access import ToolAdmin
from gtm.modules.tool_sync import recotap_switches as switches
from gtm.modules.tool_sync import brevo_lists, reddit_connect, service
from gtm.modules.tool_sync.schemas import (
    BrevoListsView,
    RecotapFeedStatus,
    ToolConnectLink,
    RecotapTierStatus,
    ToolConnectionList,
    ToolConnectionView,
    ToolDryRunResult,
    ToolSwitchBody,
    ToolTestResult,
    ToolValuesBody,
)
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/tools", tags=["marketing tool connections"])


@router.get("", response_model=ToolConnectionList)
async def list_tool_connections(session: DbSession, actor: ToolAdmin) -> ToolConnectionList:
    """Every tool the CRM can read: its fields (secrets show only whether they are saved), the switch and when it last synced."""
    return await service.listing(session)


@router.get("/brevo/lists", response_model=BrevoListsView)
async def brevo_lists_and_senders(session: DbSession, actor: ToolAdmin) -> BrevoListsView:
    """Brevo's contact lists (id, name, size) and configured senders (name, email, active). A read with the saved key: nothing is changed or sent, and the key is never returned."""
    return await brevo_lists.read(session)


@router.post("/reddit_ads/connect", response_model=ToolConnectLink)
async def connect_reddit(session: DbSession, actor: ToolAdmin) -> ToolConnectLink:
    """The Reddit consent link (read-only access). Needs the client id and secret saved. Writes only a one-use, 10-minute state on the Reddit Ads row; the connection stays OFF."""
    url = await reddit_connect.start(session, actor)
    await session.commit()
    return ToolConnectLink(url=url)


@router.get("/recotap-feed", response_model=RecotapFeedStatus)
async def recotap_feed_status(session: DbSession, actor: ToolAdmin) -> RecotapFeedStatus:
    """Whether Recotap's daily numbers and signals are written, and how many Recotap accounts the pull holds."""
    return await switches.recotap_feed_status(session)


@router.put("/recotap-feed/switch", response_model=RecotapFeedStatus)
async def switch_recotap_feed(body: ToolSwitchBody, session: DbSession, actor: ToolAdmin) -> RecotapFeedStatus:
    """Turn writing Recotap's numbers and signals on or off. Off by default; nothing is sent to Recotap either way."""
    out = await switches.set_recotap_feed(session, body.enabled)
    await session.commit()
    return out


@router.get("/recotap-tier", response_model=RecotapTierStatus)
async def recotap_tier_status(session: DbSession, actor: ToolAdmin) -> RecotapTierStatus:
    """Whether the ABM tier goes to Recotap with the daily account push, and how many accounts have a tier."""
    return await switches.recotap_tier_status(session)


@router.put("/recotap-tier/switch", response_model=RecotapTierStatus)
async def switch_recotap_tier(body: ToolSwitchBody, session: DbSession, actor: ToolAdmin) -> RecotapTierStatus:
    """Turn sending the ABM tier on or off. Off by default; the first live use is Rakesh's call (dry run, one account, then all)."""
    out = await switches.set_recotap_tier(session, body.enabled)
    await session.commit()
    return out


@router.put("/{tool}/values", response_model=ToolConnectionView)
async def save_tool_values(tool: str, body: ToolValuesBody, session: DbSession, actor: ToolAdmin) -> ToolConnectionView:
    """Save the fields that were sent (blank leaves a field as it is). Secrets are sealed; refused when the CRM has no encryption key."""
    out = await service.save_values(session, tool, body.values)
    await session.commit()
    return out


@router.post("/{tool}/test", response_model=ToolTestResult, response_model_exclude_none=True)
async def test_tool_connection(tool: str, session: DbSession, actor: ToolAdmin) -> ToolTestResult:
    """One small read-only call to the tool. Writes nothing."""
    return await service.test_connection(session, tool)


@router.post("/{tool}/dry-run", response_model=ToolDryRunResult)
async def dry_run_tool(tool: str, session: DbSession, actor: ToolAdmin, days: int | None = Query(None, description="How many days back to look (the lead forms: 1, 7 or 30). Empty: the period a run reads.")) -> ToolDryRunResult:
    """Read the latest period from the tool and show what would be written. Keeps nothing."""
    out = await service.dry_run(session, tool, days)
    await session.rollback()
    return out


@router.put("/{tool}/switch", response_model=ToolConnectionView)
async def switch_tool(tool: str, body: ToolSwitchBody, session: DbSession, actor: ToolAdmin) -> ToolConnectionView:
    """Turn the scheduled sync on or off. It cannot be turned on until every field is saved."""
    out = await service.set_enabled(session, tool, body.enabled)
    await session.commit()
    return out


@router.post("/{tool}/refresh", response_model=ToolConnectionView)
async def refresh_tool(tool: str, session: DbSession, actor: ToolAdmin) -> ToolConnectionView:
    """Run the sync now, exactly as the schedule would. Only while the sync is on; the result (or the failure) shows on the card."""
    out = await service.refresh(session, tool)
    await session.commit()
    return out
