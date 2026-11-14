"""Keeping the cached library in step with the sheet: Sync now, an hourly look at Drive's modifiedTime, and link checks (spec 33.15, 33.16)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_workspace import GoogleError, Workspace, checkable, file_id_of
from gtm.modules.sales_library import parsing, partner_folder
from gtm.modules.sales_library.models import LibraryItemRecord, LibraryLogRecord, LibrarySettingsRecord, ProofPointRecord, RoiInputRecord

logger = logging.getLogger(__name__)

_i = LibraryItemRecord
_p = ProofPointRecord
HOURLY = timedelta(hours=1)
WEEKLY = timedelta(days=7)
MASTER_LINK = "https://docs.google.com/spreadsheets/d/1JVLOOLbXgK36Wbmj1qtQ-fqly0skjOzbid3d2V9iVR8"


async def settings_of(session: AsyncSession) -> LibrarySettingsRecord:
    row = await session.get(LibrarySettingsRecord, 1)
    if row is None:
        row = LibrarySettingsRecord(id=1, master_link=MASTER_LINK, last_summary={}, modified_times={})
        session.add(row)
        await session.flush()
    return row


async def _apply_items(session: AsyncSession, parsed: list[parsing.ParsedItem], now: datetime) -> tuple[dict[str, list[str]], list[LibraryItemRecord]]:
    existing = {(row.tab, row.link or f"name:{row.name.strip().lower()}"): row for row in (await session.scalars(select(_i))).all()}
    summary: dict[str, list[str]] = {"added": [], "changed": [], "removed": []}
    to_check: list[LibraryItemRecord] = []
    seen: set[tuple[str, str]] = set()
    for item in parsed:
        if item.key in seen:
            continue
        seen.add(item.key)
        row = existing.get(item.key)
        if row is None:
            row = _i(motion=item.motion, tab=item.tab, row=item.row, name=item.name, use=item.use, package=item.package, status=item.status, link=item.link, audience=item.audience, row_hash=item.row_hash, first_seen_at=now, updated_at=now)
            session.add(row)
            summary["added"].append(item.name)
            if item.link:
                to_check.append(row)
            continue
        came_back = row.removed_at is not None
        row.row = item.row
        if came_back or row.row_hash != item.row_hash:
            link_changed = row.link != item.link
            row.motion, row.name, row.use, row.package, row.status, row.link, row.audience = item.motion, item.name, item.use, item.package, item.status, item.link, item.audience
            row.row_hash, row.updated_at, row.removed_at = item.row_hash, now, None
            summary["added" if came_back else "changed"].append(item.name)
            if item.link and (link_changed or came_back):
                to_check.append(row)
    for key, row in existing.items():
        if key not in seen and row.removed_at is None:
            row.removed_at, row.updated_at = now, now
            summary["removed"].append(row.name)
    return summary, to_check


async def _apply_proof(session: AsyncSession, parsed: list[parsing.ParsedProof], now: datetime) -> tuple[dict[str, int], list[ProofPointRecord]]:
    existing = {(row.industry.lower(), row.client.lower(), (row.use_case or "").lower(), (row.metric or "").lower()): row for row in (await session.scalars(select(_p))).all()}
    counts = {"added": 0, "changed": 0, "removed": 0}
    to_check: list[ProofPointRecord] = []
    seen = set()
    for item in parsed:
        if item.key in seen:
            continue
        seen.add(item.key)
        row = existing.get(item.key)
        if row is None:
            row = _p(industry=item.industry, client=item.client, use_case=item.use_case, metric=item.metric, impact=item.impact, video_name=item.video_name, video_link=item.video_link, row_hash=item.row_hash, first_seen_at=now, updated_at=now)
            session.add(row)
            counts["added"] += 1
            if item.video_link:
                to_check.append(row)
        elif row.removed_at is not None or row.row_hash != item.row_hash:
            link_changed = row.video_link != item.video_link
            row.impact, row.video_name, row.video_link, row.use_case, row.metric = item.impact, item.video_name, item.video_link, item.use_case, item.metric
            row.row_hash, row.updated_at, row.removed_at = item.row_hash, now, None
            counts["changed"] += 1
            if item.video_link and link_changed:
                to_check.append(row)
    for key, row in existing.items():
        if key not in seen and row.removed_at is None:
            row.removed_at, row.updated_at = now, now
            counts["removed"] += 1
    return counts, to_check


async def _check_links(google: Workspace, user_id: Any, rows: list[Any], now: datetime, *, field: str) -> int:
    broken = 0
    for row in rows:
        url = getattr(row, field)
        if not url or not checkable(url):
            continue
        try:
            row.link_ok = await google.link_opens(user_id, url)
        except GoogleError as error:
            logger.warning("A library link check didn't finish: %s", error)
            continue
        row.link_checked_at = now
        broken += 0 if row.link_ok else 1
    return broken


def _sheet_id_named(items: list[parsing.ParsedItem], wanted: str) -> tuple[str | None, str | None]:
    for item in items:
        if item.name.strip().lower().startswith(wanted) and item.link:
            found = file_id_of(item.link)
            if found:
                return found, item.link
    return None, None


async def sync(session: AsyncSession, google: Workspace, now: datetime, *, by_id: Any = None) -> dict[str, Any]:
    """Re-read the sheets and apply only what changed. Any problem is on the page, and what's cached stays in use."""
    settings = await settings_of(session)
    reader = by_id or settings.reader_id
    master = file_id_of(settings.master_link)
    settings.last_checked_at = now
    if reader is None or master is None:
        settings.last_error = "Nobody's Google account can read the library yet. Press Sync now to use yours." if master else "That isn't a Google Sheet link."
        await session.commit()
        return {"error": settings.last_error}
    try:
        times = {"master": await google.modified_time(reader, master)}
        sheet = await google.read_sheet(reader, master)
        parsed, problems = parsing.parse_items(sheet)
        if not parsed:
            # An empty read must not mark the whole library as removed.
            raise GoogleError(problems[0] if problems else "The sheet has no rows the CRM can read.")
        summary, to_check = await _apply_items(session, parsed, now)
        proof_id, _ = _sheet_id_named(parsed, parsing.PROOF_ITEM)
        proof_counts: dict[str, int] = {"added": 0, "changed": 0, "removed": 0}
        proof_check: list[ProofPointRecord] = []
        if proof_id:
            times["proof"] = await google.modified_time(reader, proof_id)
            proof_rows = parsing.parse_proof(await google.read_sheet(reader, proof_id))
            if proof_rows:
                proof_counts, proof_check = await _apply_proof(session, proof_rows, now)
            else:
                problems.append("The proof sheet has no \"Impact by Industry\" rows the CRM can read.")
        roi_id, roi_link = _sheet_id_named(parsed, parsing.ROI_ITEM)
        roi_count = 0
        if roi_id and roi_link:
            times["roi"] = await google.modified_time(reader, roi_id)
            inputs = parsing.parse_roi_inputs(await google.read_sheet(reader, roi_id))
            if inputs:
                await session.execute(delete(RoiInputRecord))
                session.add_all(RoiInputRecord(template_link=roi_link, label=item.label, tab=item.tab, cell=item.cell, unit=item.unit, updated_at=now) for item in inputs)
                roi_count = len(inputs)
            else:
                problems.append("The ROI template's inputs tab couldn't be read.")
        await session.flush()
        broken = await _check_links(google, reader, to_check, now, field="link") + await _check_links(google, reader, proof_check, now, field="video_link")
    except GoogleError as error:
        settings.last_error = str(error)
        await session.commit()
        return {"error": str(error)}
    files = {name: file_id for name, file_id in (("proof", proof_id), ("roi", roi_id)) if file_id}
    result = {**summary, "proof": proof_counts, "roi_inputs": roi_count, "problems": problems, "links_broken": broken, "files": files}
    settings.last_summary, settings.last_sync_at, settings.last_sync_by_id, settings.last_error = result, now, by_id, "; ".join(problems) or None
    settings.modified_times = {name: value for name, value in times.items() if value}
    settings.reader_id = reader
    session.add(LibraryLogRecord(kind="sync", by_id=by_id, summary=result, created_at=now))
    await session.commit()
    return result


async def _changed_since_sync(google: Workspace, settings: LibrarySettingsRecord) -> bool:
    master = file_id_of(settings.master_link)
    if master is None or settings.reader_id is None:
        return False
    known = settings.modified_times or {}
    if not known.get("master"):
        return True
    for name, file_id in {"master": master, **((settings.last_summary or {}).get("files") or {})}.items():
        if await google.modified_time(settings.reader_id, file_id) != known.get(name):
            return True
    return False


async def check_all_links(session: AsyncSession, google: Workspace, now: datetime) -> int:
    settings = await settings_of(session)
    if settings.reader_id is None:
        return 0
    items = (await session.scalars(select(_i).where(_i.removed_at.is_(None), _i.link.is_not(None)))).all()
    proof = (await session.scalars(select(_p).where(_p.removed_at.is_(None), _p.video_link.is_not(None)))).all()
    broken = await _check_links(google, settings.reader_id, list(items), now, field="link") + await _check_links(google, settings.reader_id, list(proof), now, field="video_link")
    settings.last_link_check_at = now
    await session.commit()
    return broken


async def _partner_folder(session: AsyncSession, google: Workspace, settings: LibrarySettingsRecord, now: datetime) -> dict[str, Any]:
    """The Partnerships Data room folder, when one is set: what's asked for now, else an hourly look. No link, no work."""
    if not settings.partner_folder_link:
        return {}
    asked = settings.partner_folder_sync_requested_at is not None
    if not asked and settings.partner_folder_checked_at is not None and now - settings.partner_folder_checked_at < HOURLY:
        return {}
    settings.partner_folder_sync_requested_at = None
    try:
        result = await partner_folder.sync_folder(session, google, settings, now)
    except GoogleError as error:
        settings.partner_folder_error = str(error)
        result = {"error": str(error)}
    await session.commit()
    return {"partner_folder": result}


async def tick(session: AsyncSession, google: Workspace, now: datetime) -> dict[str, Any]:
    """What's asked for now, an hourly look for changes, and the weekly look at every link."""
    settings = await settings_of(session)
    await session.commit()
    done: dict[str, Any] = {}
    if settings.sync_requested_at is not None:
        by_id = settings.sync_requested_by_id
        settings.sync_requested_at, settings.sync_requested_by_id = None, None
        done["sync"] = await sync(session, google, now, by_id=by_id)
    elif settings.reader_id is not None and (settings.last_checked_at is None or now - settings.last_checked_at >= HOURLY):
        settings.last_checked_at = now
        try:
            changed = await _changed_since_sync(google, settings)
        except GoogleError as error:
            settings.last_error = str(error)
            changed = False
        await session.commit()
        if changed:
            done["sync"] = await sync(session, google, now)
    done.update(await _partner_folder(session, google, settings, now))
    if settings.reader_id is not None and (settings.last_link_check_at is None or now - settings.last_link_check_at >= WEEKLY):
        done["links_broken"] = await check_all_links(session, google, now)
    return done
