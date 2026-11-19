"""Settings > Integrations: the Google (Search Console + GA4) card. Marketing admins only, in any workspace (the card is on Settings, not the Control panel). The key is write-only; nothing here ever returns it."""

from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.google_sync import reread, service
from gtm.modules.google_sync.schemas import (
    GoogleSyncBackfillBody,
    GoogleSyncBackfillResult,
    GoogleSyncDryRunBody,
    GoogleSyncKeyBody,
    GoogleSyncRereadResult,
    GoogleSyncSettingsBody,
    GoogleSyncStatus,
    GoogleSyncSwitchBody,
    GoogleSyncTestResult,
    GoogleSyncWeek,
)
from gtm.modules.tool_sync.access import ToolAdmin
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/control/google-sync", tags=["marketing control panel"])


@router.get("", response_model=GoogleSyncStatus)
async def google_sync_status(session: DbSession, actor: ToolAdmin) -> GoogleSyncStatus:
    """The switch, whether a key is saved, the service account's email, when it last synced and the last runs."""
    return await service.status(session)


@router.put("/key", response_model=GoogleSyncStatus)
async def google_sync_save_key(body: GoogleSyncKeyBody, session: DbSession, actor: ToolAdmin) -> GoogleSyncStatus:
    """Save the service account key (sealed). Refused when the CRM has no encryption key. Never returned."""
    await service.save_key(session, body.key)
    await session.commit()
    return await service.status(session)


@router.post("/test", response_model=GoogleSyncTestResult)
async def google_sync_test(session: DbSession, actor: ToolAdmin) -> GoogleSyncTestResult:
    """One small read-only report from Search Console and from GA4. Writes nothing."""
    return await service.test_connection(session)


@router.put("/switch", response_model=GoogleSyncStatus)
async def google_sync_switch(body: GoogleSyncSwitchBody, session: DbSession, actor: ToolAdmin) -> GoogleSyncStatus:
    """Turn the weekly sync on or off. It cannot be turned on without a saved key."""
    await service.set_enabled(session, body.enabled)
    await session.commit()
    return await service.status(session)


@router.post("/dry-run", response_model=GoogleSyncWeek)
async def google_sync_dry_run(body: GoogleSyncDryRunBody, session: DbSession, actor: ToolAdmin) -> GoogleSyncWeek:
    """Read one finished week from Google and show exactly what would be written. Keeps nothing."""
    result = await service.dry_run(session, body.week_start)
    await session.rollback()
    return result


@router.post("/backfill", response_model=GoogleSyncBackfillResult)
async def google_sync_backfill(
    body: GoogleSyncBackfillBody, session: DbSession, actor: ToolAdmin
) -> GoogleSyncBackfillResult:
    """Fill in past weeks, three at a time, oldest first. Dry run (the default) shows what the next weeks would write and keeps nothing. Press again until remaining is 0."""
    result = await service.backfill(session, body.weeks, dry_run=body.dry_run)
    if body.dry_run:
        await session.rollback()
    return result


@router.post("/reread", response_model=GoogleSyncRereadResult)
async def google_sync_reread(session: DbSession, actor: ToolAdmin) -> GoogleSyncRereadResult:
    """Read the SITE numbers of the last 2 finished weeks again now (GA4 and Search Console totals, event counts, listing referrals; not the per-page pass, so it takes seconds). Idempotent; typed or uploaded numbers are never overwritten. Refused while another re-read is running."""
    return await reread.run(session)


@router.put("/settings", response_model=GoogleSyncStatus)
async def google_sync_settings(body: GoogleSyncSettingsBody, session: DbSession, actor: ToolAdmin) -> GoogleSyncStatus:
    """The GA4 event name that counts a finished ROI calculator. Empty clears it."""
    await service.set_calculator_event(session, body.calculator_event)
    await session.commit()
    return await service.status(session)
