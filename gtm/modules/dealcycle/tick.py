"""The deal cycle's minute: each part on its own, so one that fails doesn't hold up the rest. The classic worker passes in the Google access."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail
from gtm.integrations.google_workspace import TokenSource, Workspace
from gtm.modules.dealcycle import calendar, commitments, dayreview, documents, drafts, duplicates, ladder, meetings, mermaid, momentum, notes, rep_acted, stages, store
from gtm.modules.dealcycle.vocabulary import PARTNER_SLOT
from gtm.modules.ownershiphealth import job as ownership_job
from gtm.modules.prompts import versions
from gtm.modules.sales_library import sync as library_sync
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.platform import workspace

logger = logging.getLogger(__name__)


async def _safely(session: AsyncSession, name: str, work: Callable[[], Awaitable[Any]], results: dict[str, Any]) -> None:
    try:
        results[name] = await work()
    except Exception:
        logger.exception("The deal cycle's %s step failed", name)
        await session.rollback()
        results[name] = "failed"


async def run(session: AsyncSession, google: Workspace, gmail: Gmail, tokens: TokenSource, now: datetime, *, allowed: bool, render: mermaid.Renderer = mermaid.render_png) -> dict[str, Any]:
    """The library and the Templates doc only read or write Beacon's own files, so they run anywhere. The rest runs where the schedule's allowed."""
    results: dict[str, Any] = {}
    await _safely(session, "library", lambda: library_sync.tick(session, google, now), results)
    await _safely(session, "templates", lambda: versions.export_templates(session, google, now), results)
    if not allowed:
        return results
    settings = await store.settings_of(session)
    if settings.started_at is None:
        settings.started_at = now
    started_at = settings.started_at
    await session.commit()

    async def committed(work: Awaitable[Any]) -> Any:
        found = await work
        await session.commit()
        return found

    await _safely(session, "booked", lambda: meetings.scan_booked(session, now), results)
    await _safely(session, "moved_to_demo", lambda: meetings.scan_moved_to_demo(session, started_at, now), results)
    await _safely(session, "in_step", lambda: meetings.keep_in_step(session, now), results)
    await _safely(session, "before", lambda: meetings.before_meetings(session, now), results)
    await _safely(session, "notes", lambda: notes.check(session, google, now), results)
    await _safely(session, "inbound", lambda: meetings.scan_inbound(session, started_at, now), results)
    await _safely(session, "held_by_hand", lambda: committed(stages.scan_held_by_hand(session, started_at, now)), results)
    await _safely(session, "lost", lambda: committed(stages.scan_lost(session, started_at, now)), results)
    await _safely(session, "reminders", lambda: committed(commitments.write_due_reminders(session, now)), results)
    await _safely(session, "duplicate_deals", lambda: duplicates.tick(session, now), results)
    await _safely(session, "ownership_health", lambda: ownership_job.tick(session, now), results)
    await _safely(session, "answers", lambda: committed(dayreview.scan_answers(session, now)), results)
    await _safely(session, "pricing_release", lambda: drafts.release_false_pricing(session, now), results)
    await _safely(session, "calendar", lambda: calendar.process_pending(session, google, now), results)
    await _safely(session, "watch", lambda: momentum.daily_watch(session, now), results)
    await _safely(session, "documents", lambda: documents.make_pending(session, google, render, now), results)
    await _safely(session, "edited", lambda: documents.check_edited(session, google, now), results)
    await _safely(session, "rep_acted", lambda: rep_acted.run(session, now), results)
    await _safely(session, "ladder_sync", lambda: ladder.sync(session, now), results)
    await _safely(session, "ladder", lambda: ladder.fire(session, now), results)
    await _safely(session, "sends", lambda: drafts.run_sends(session, gmail, google, tokens, now), results)
    await partner_pass(session, now, results, google)
    return results


async def partner_pass(session: AsyncSession, now: datetime, results: dict[str, Any], google: Workspace | None = None) -> None:
    """Partner deals, in Partnerships, by its own deal assistant (46.8, 46.12): only once an admin turns it on."""
    slot = await session.get(StudioJobSlotRecord, PARTNER_SLOT)
    if slot is None or not slot.ready:
        return
    workspace.scope(session, workspace.PARTNER)
    try:
        for name, step in (("booked", meetings.scan_booked), ("in_step", meetings.keep_in_step), ("before", meetings.before_meetings), ("watch", momentum.daily_watch)):
            await _safely(session, f"partner_{name}", lambda step=step: step(session, now), results)
            if name == "before" and google is not None:  # once the meeting is held its notes move the deal to Meeting done, as in Sales
                await _safely(session, "partner_notes", lambda: notes.check(session, google, now), results)
    finally:
        workspace.scope(session, workspace.SALES)
