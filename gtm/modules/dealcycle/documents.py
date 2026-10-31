"""Making the documents an agent wrote, in the deal's Drive folder, for the AE to edit (spec 33.3, 33.16). Nothing goes to anyone from here."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

import markdown
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_workspace import CellNote, GoogleError, Workspace, file_id_of
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.dealcycle import mermaid, store
from gtm.modules.dealcycle.models import DealDocumentRecord, DealStateRecord
from gtm.modules.dealcycle.vocabulary import DOC, DOC_FAILED, DOC_PENDING, DOC_READY, ROI
from gtm.modules.deals.models import DealRecord
from gtm.modules.sales_library import parsing
from gtm.modules.sales_library.models import LibraryItemRecord, RoiInputRecord

logger = logging.getLogger(__name__)
_d = DealDocumentRecord
BATCH = 10
EDIT_CHECK = timedelta(minutes=15)


async def _folder(session: AsyncSession, google: Workspace, deal: DealRecord, state: DealStateRecord, user_id: Any, now: datetime) -> str:
    """The deal's folder, made the first time it's needed."""
    if not state.drive_folder_id:
        made = await google.create_folder(user_id, deal.name, None)
        state.drive_folder_id = made.id
    await _share_folder(session, google, state, user_id, now)
    return state.drive_folder_id


async def _share_folder(session: AsyncSession, google: Workspace, state: DealStateRecord, user_id: Any, now: datetime) -> None:
    """John and Annie can edit everything in it, so the files survive staff changes. If Google says no, the document still gets made and the next one tries again."""
    if state.folder_shared_at is not None:
        return
    editors = (await store.settings_of(session)).document_editors or []
    try:
        await google.share_with_editors(user_id, state.drive_folder_id, editors)
    except GoogleError as error:
        logger.warning("A deal folder couldn't be shared: %s", error)
        return
    state.folder_shared_at = now


def html_of(text: str) -> str:
    body = markdown.markdown(text, extensions=["tables", "fenced_code"])
    return f"<html><body>{body}</body></html>"


async def _make_doc(session: AsyncSession, google: Workspace, render: mermaid.Renderer, deal: DealRecord, row: DealDocumentRecord, folder: str, now: datetime) -> None:
    text, flags = await mermaid.with_pictures(row.content_markdown or "", render)
    made = await google.upload_doc(row.owner_id, row.title, html_of(text), folder)
    row.drive_file_id, row.url, row.created_modified_time, row.flags, row.status, row.error, row.updated_at = made.id, made.url, made.modified_time, [*(row.flags or []), *flags], DOC_READY, None, now


async def _template_link(session: AsyncSession, named: str | None) -> str | None:
    """The row the agent named, if the library has it. Anything else isn't copied."""
    rows = (await session.scalars(select(LibraryItemRecord).where(LibraryItemRecord.removed_at.is_(None), LibraryItemRecord.link.is_not(None)))).all()
    if named and any(row.link == named for row in rows):
        return named
    return next((row.link for row in rows if row.name.strip().lower().startswith(parsing.ROI_ITEM)), None)


def _number(value: Any) -> Any:
    if isinstance(value, str):
        cleaned = value.replace(",", "").replace("$", "").strip()
        try:
            return float(cleaned) if "." in cleaned else int(cleaned)
        except ValueError:
            return value
    return value


async def _make_roi(session: AsyncSession, google: Workspace, deal: DealRecord, row: DealDocumentRecord, folder: str, now: datetime) -> None:
    """A copy of the template: each input in its cell with its source as a note, and the company's name in the titles. Formulas are never touched."""
    roi = row.roi or {}
    template = await _template_link(session, roi.get("template_link"))
    file_id = file_id_of(template)
    if file_id is None:
        raise GoogleError("The Sales Library has no ROI template to copy.")
    account = await session.get(AccountRecord, deal.company_id) if deal.company_id else None
    company = account.name if account is not None else deal.name
    name = f"{company} × Beacon | ROI model (draft)"
    made = await google.copy_file(row.owner_id, file_id, name, folder)
    copy = await google.read_sheet(row.owner_id, made.id)
    cells = {(input_row.label.strip().lower()): input_row for input_row in (await session.scalars(select(RoiInputRecord).where(RoiInputRecord.template_link == template))).all()}
    formulas = {f"'{tab.title}'!{parsing._column_letter(column)}{number}" for tab in copy.tabs for number, cells_in_row in enumerate(tab.rows, start=1) for column, cell in enumerate(cells_in_row) if cell.formula}
    values: dict[str, Any] = {}
    notes: list[CellNote] = []
    flags: list[str] = []
    if str(roi.get("currency") or "USD").upper() != "USD":
        flags.append(f"The agent gave these figures in {roi['currency']}. The model is in US dollars, so check every number.")
    for item in roi.get("inputs") or []:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        target = cells.get(label.lower())
        where = f"'{target.tab}'!{target.cell}" if target is not None else None
        if target is None or where in formulas:
            flags.append(f'"{label}" has no input cell on the template, so it wasn\'t filled in.')
            continue
        values[where] = _number(item.get("value"))
        if item.get("source"):
            notes.append(CellNote(tab=target.tab, cell=target.cell, note=str(item["source"])))
    for where, text in parsing.title_cells(copy).items():
        values[where] = text.replace("Company", company, 1)
    await google.write_cells(row.owner_id, made.id, values)
    await google.add_notes(row.owner_id, made.id, notes)
    gaps = [str(gap) for gap in roi.get("gaps") or []]
    row.title, row.drive_file_id, row.url, row.flags, row.status, row.error, row.updated_at = name, made.id, made.url, [*(row.flags or []), *flags], DOC_READY, None, now
    row.ae_checklist = list(dict.fromkeys([*(row.ae_checklist or []), *gaps]))
    # The sheet's modified by the fill. Edited means changed after this.
    row.created_modified_time = await google.modified_time(row.owner_id, made.id)


async def make_pending(session: AsyncSession, google: Workspace, render: mermaid.Renderer, now: datetime) -> int:
    rows = (await session.scalars(select(_d).where(_d.status == DOC_PENDING).order_by(_d.created_at).limit(BATCH))).all()
    made = 0
    for row in rows:
        deal = await session.get(DealRecord, row.deal_id)
        if deal is None or deal.deleted_at is not None or row.owner_id is None:
            row.status, row.error = DOC_FAILED, "This deal has nobody to own the document."
            await session.commit()
            continue
        state = await store.state_of(session, deal.id)
        try:
            folder = await _folder(session, google, deal, state, row.owner_id, now)
            if row.kind == ROI:
                await _make_roi(session, google, deal, row, folder, now)
            elif row.kind == DOC:
                await _make_doc(session, google, render, deal, row, folder, now)
            made += 1
        except GoogleError as error:
            logger.warning("A deal document couldn't be made: %s", error)
            row.status, row.error, row.updated_at = DOC_FAILED, f"{error} Reconnect Google in Settings, then regenerate it.", now
        await session.commit()
    return made


async def check_edited(session: AsyncSession, google: Workspace, now: datetime) -> int:
    """The card says "edited" once someone's changed it in Google Docs (spec 33.7)."""
    due = now - EDIT_CHECK
    rows = (await session.scalars(select(_d).where(_d.status == DOC_READY, _d.edited.is_(False), _d.drive_file_id.is_not(None), (_d.edit_checked_at.is_(None)) | (_d.edit_checked_at <= due)).limit(BATCH * 3))).all()
    changed = 0
    for row in rows:
        row.edit_checked_at = now
        try:
            current = await google.modified_time(row.owner_id, row.drive_file_id)
        except GoogleError:
            continue
        if current and row.created_modified_time and current != row.created_modified_time:
            row.edited, row.updated_at = True, now
            changed += 1
    await session.commit()
    return changed
