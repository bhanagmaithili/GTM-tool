"""Settings → Migration → Import rep sheet: the preview, the import, and the rows waiting for Annie."""
from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration import existing_rows, journal, service, sheet_import, sheets
from gtm.modules.migration.matching import Index, load_people
from gtm.modules.migration.models import MigrationJobRecord, MigrationUnmatchedRowRecord
from gtm.modules.migration.records import load_companies
from gtm.modules.migration.schemas import ColumnView, MigrationOverview, SheetPreview, SheetResult, TabPreview
from gtm.modules.migration.vocabulary import DONE, DRY_RUN_DONE, M2, M5, NOT_STARTED, RUNNING
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

_u = MigrationUnmatchedRowRecord


def preview(actor: Actor, file_name: str, data: bytes) -> SheetPreview:
    """What's in the file and which column looks like what. Nothing's written or kept, and the import sends the file again."""
    service.require_admin(actor)
    tabs = sheets.read(file_name, data)
    views = []
    for tab in tabs:
        columns = []
        for position, header in enumerate(tab.headers):
            example = next((sheets.cell_text(row[position]) for row in tab.rows if position < len(row) and sheets.cell_text(row[position])), None)
            columns.append(ColumnView(header=header, field=tab.mapping[header], example=example[:80] if example else None))
        views.append(TabPreview(name=tab.name, rows=len(tab.rows), columns=columns))
    return SheetPreview(file_name=file_name, fields=list(sheets.FIELDS), tabs=views)


async def _confirmed(session: AsyncSession) -> None:
    if (await service.settings_of(session)).snapshot_confirmed_at is None:
        raise Conflict("Confirm the snapshot first.")


async def _late_sheet_replans(session: AsyncSession, now: datetime) -> None:
    """Eligibility runs again after a late sheet (spec 31.4). What's already gone to prospecting stays as it is."""
    job = await session.get(MigrationJobRecord, M5, with_for_update=True)
    if job is not None and job.status in (DRY_RUN_DONE, RUNNING, DONE):
        job.status, job.finished_at, job.updated_at = NOT_STARTED, None, now


async def import_sheet(session: AsyncSession, actor: Actor, file_name: str, data: bytes, rep_id: uuid.UUID, mappings: dict[str, dict[str, str | None]], now: datetime) -> SheetResult:
    service.require_admin(actor)
    await _confirmed(session)
    rep = await session.get(UserRecord, rep_id)
    if rep is None:
        raise NotFound("That rep isn't on the team.")
    tabs = sheets.read(file_name, data)
    for mapping in mappings.values():
        unknown = {field for field in mapping.values() if field and field not in sheets.FIELDS}
        if unknown:
            raise Unprocessable(f"Not a field this can import: {', '.join(sorted(unknown))}.")
    batch = await journal.open_batch(session, M2, f"{rep.name}: {file_name}", actor.user_id, now)
    batch.rep_id = rep.id
    job = await session.get(MigrationJobRecord, M2, with_for_update=True)
    job.status, job.started_at, job.updated_at = RUNNING if job.status != DONE else DONE, job.started_at or now, now
    await session.commit()
    tally = await sheet_import.import_tabs(session, batch, rep.id, rep.name, file_name, tabs, mappings, now)
    job = await session.get(MigrationJobRecord, M2, with_for_update=True, populate_existing=True)
    total = dict(job.counts or {})
    for name, value in asdict(tally).items():
        total[name] = int(total.get(name) or 0) + value
    job.counts, job.updated_at = total, now
    await _late_sheet_replans(session, now)
    await session.commit()
    return SheetResult(rows=tally.rows, created=tally.created, matched=tally.matched, filled=tally.filled, unmatched=tally.unmatched, notes=tally.notes, conflicts=tally.conflicts, different_company=tally.different_company)


async def _open_row(session: AsyncSession, row_id: uuid.UUID) -> _u:
    row = await session.get(_u, row_id, with_for_update=True)
    if row is None or row.status != "open":
        raise NotFound("That row isn't waiting any more.")
    return row


async def _place_row(session: AsyncSession, actor: Actor, row: _u, company_id: uuid.UUID | None, now: datetime) -> bool:
    companies = await load_companies(session)
    company = None
    if company_id is not None:
        company = companies.by_id.get(company_id)
        if company is None:
            raise NotFound("That company isn't in the CRM.")
    fields = {name: value for name, value in (row.data or {}).items() if name in sheet_import.Row.__dataclass_fields__}
    parsed = sheet_import.Row(**fields)
    rep = await session.get(UserRecord, row.rep_id) if row.rep_id else None
    batch = await journal.open_batch(session, M2, f"{actor.name} placed a {row.file_name or 'sheet'} row", actor.user_id, now)
    tally = sheet_import.Tally()
    sheet = sheet_import.Sheet(session, batch, row.rep_id, rep.name if rep else (row.file_name or "Sheet"), row.file_name or "Sheet", row.tab or "", companies, Index(await load_people(session)), tally, now)
    if parsed.origin == existing_rows.ORIGIN:
        # It came from the existing-data folder, so it goes back in the same way, with its deal.
        if row.rep_id is None:
            sheet.source, sheet.detail = existing_rows.SOURCE, f"{row.file_name}/{row.tab}"
        sheet.tally = tally = existing_rows.Tally()
        await existing_rows.take_row(sheet, await existing_rows.load_book(session), parsed, row.row_number, company=company)
    else:
        await sheet_import.take_row(sheet, parsed, row.row_number, company=company)
    batch.counts = asdict(tally)
    if tally.unmatched:
        # It's still waiting: the row it would have added again is this one.
        for added in [item for item in session.new if isinstance(item, _u)]:
            session.expunge(added)
        await session.delete(batch)
        return False
    row.status = "placed"
    await _late_sheet_replans(session, now)
    return True


async def map_row(session: AsyncSession, actor: Actor, row_id: uuid.UUID, company_id: uuid.UUID, now: datetime) -> MigrationOverview:
    service.require_admin(actor)
    await _place_row(session, actor, await _open_row(session, row_id), company_id, now)
    await session.commit()
    return await service.overview(session, actor)


async def retry_row(session: AsyncSession, actor: Actor, row_id: uuid.UUID, now: datetime) -> MigrationOverview:
    """Try the rules again, as the company may be in the CRM by now."""
    service.require_admin(actor)
    if not await _place_row(session, actor, await _open_row(session, row_id), None, now):
        raise Conflict("There's still no company for it. Choose one, or discard it.")
    await session.commit()
    return await service.overview(session, actor)


async def discard_row(session: AsyncSession, actor: Actor, row_id: uuid.UUID, now: datetime) -> MigrationOverview:
    service.require_admin(actor)
    row = await _open_row(session, row_id)
    row.status = "discarded"
    await session.commit()
    return await service.overview(session, actor)
