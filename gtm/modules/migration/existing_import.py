"""M2b (spec 31.16): Rakesh's folder of existing deals, prospects, contacts and enrichment. Prospecting waits for this, so no credits go on what Beacon already has.

The link is pasted on Settings → Migration. The worker has the Google access, so it lists the folder on its next tick, someone checks what it found, and the worker imports it. Files are read, not kept.

Reading the folder again only offers what's new or changed since it was imported, so a rep's late sheet can join without the rest going in twice (spec 31.17).
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_workspace import GoogleError, Workspace, file_id_of
from gtm.modules.migration import existing_accounts, existing_rows, journal, sheet_import, sheets
from gtm.modules.migration.matching import Index, load_people
from gtm.modules.migration.models import MigrationBatchRecord, MigrationJobRecord, MigrationSettingsRecord, MigrationUnmatchedRowRecord
from gtm.modules.migration.records import load_companies
from gtm.modules.migration.vocabulary import DONE, DRY_RUN_DONE, M2, M2B, M3, M4, M5, NOT_STARTED, RUNNING, STOPPED
from gtm.platform.identity import UserRecord

logger = logging.getLogger(__name__)
LISTING, CHECKING, IMPORTING = "list", "check", "import"
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
# A shortcut's name needn't end the way its file does, so the kind comes from the file.
_BY_MIME = {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx", "application/vnd.ms-excel.sheet.macroenabled.12": ".xlsm", "text/csv": ".csv", "text/tab-separated-values": ".tsv"}
_SHEET_NAMES = re.compile(r"\.(xlsx|xlsm|csv|tsv)$", re.I)
_COMMIT_EVERY = 200
_READ_ME = re.compile(r"^\s*(read ?me|notes?|instructions?|about)\s*$", re.I)
_FILL_TAB = re.compile(r"need(s)?\s*prospect", re.I)
_TRACKING_TAB = re.compile(r"not needed|only for tracking|tracking only|^dump", re.I)
# Research notes and investor lists have no contacts to take.
_NOT_CONTACTS_TAB = re.compile(r"research|investor", re.I)
_INVESTORS = re.compile(r"investor", re.I)
IMPORT, FILL, TRACKING, ACCOUNTS, SKIP = "import", "fill", "tracking", "accounts", "skip"
ROLES = frozenset({IMPORT, FILL, TRACKING, ACCOUNTS, SKIP})
_SHOWN_NOTES = 20
_DIRECT_MARK = re.compile(r"^\s*d\+", re.I)
_u = MigrationUnmatchedRowRecord


def _readable(entry: dict[str, Any]) -> bool:
    return entry["mime"] == SHEET_MIME or entry["mime"].lower() in _BY_MIME or bool(_SHEET_NAMES.search(entry["name"]))


async def _tabs_of(google: Workspace, reader: uuid.UUID, entry: dict[str, Any]) -> list[sheets.Tab]:
    if entry["mime"] == SHEET_MIME:
        grid = await google.read_sheet(reader, entry["id"])
        tabs = [sheets.tab_from(tab.title, [[cell.text for cell in row] for row in tab.rows]) for tab in grid.tabs]
        return [tab for tab in tabs if tab is not None]
    name = entry["name"] if _SHEET_NAMES.search(entry["name"]) else f"{entry['name']}{_BY_MIME.get(entry['mime'].lower(), '')}"
    return sheets.read(name, await google.download(reader, entry["id"]), max_bytes=sheets.MAX_FOLDER_BYTES)


async def _reps(session: AsyncSession) -> list[UserRecord]:
    return list((await session.scalars(select(UserRecord).where(UserRecord.role.in_(("ae", "sdr")), UserRecord.is_active.is_(True)))).all())


def _rep_in(name: str, reps: list[UserRecord], owner: str | None = None) -> uuid.UUID | None:
    """A rep's own sheet says whose it is in its name: their full name, or a first name nobody else has. Failing that, it's the rep's whose Drive it's in. It can be changed before importing."""
    words = f" {re.sub(r'[^a-z0-9]+', ' ', name.lower())} "
    full = [rep for rep in reps if f" {rep.name.strip().lower()} " in words]
    if len(full) == 1:
        return full[0].id
    first = [rep for rep in reps if rep.name.strip() and f" {rep.name.split()[0].lower()} " in words]
    if len(first) == 1:
        return first[0].id
    return next((rep.id for rep in reps if owner and (rep.email or "").lower() == owner.lower()), None)


def _role_of(tab: sheets.Tab, mapping: dict[str, str | None]) -> str:
    """What a tab is for, from its name and its columns. It can be changed before importing."""
    people = sheets.holds_people(mapping)
    if _READ_ME.match(tab.name) or _NOT_CONTACTS_TAB.search(tab.name) or (not people and any(_INVESTORS.search(header) for header in tab.headers)):
        return SKIP
    if _FILL_TAB.search(tab.name):
        return FILL
    if _TRACKING_TAB.search(tab.name):
        return TRACKING
    return ACCOUNTS if not people and "company" in mapping.values() else IMPORT


def _preview_tab(tab: sheets.Tab) -> dict[str, Any]:
    mapping = sheets.detect(tab.headers, existing=True)
    columns = []
    for position, header in enumerate(tab.headers):
        example = next((sheets.cell_text(row[position]) for row in tab.rows if position < len(row) and sheets.cell_text(row[position])), None)
        columns.append({"header": header, "field": mapping[header], "example": example[:80] if example else None})
    found = {"name": tab.name, "rows": len(tab.rows), "columns": columns, "role": _role_of(tab, mapping)}
    if _READ_ME.match(tab.name):
        # It's for reading, not importing, so it starts unticked with its words on the page.
        lines = [": ".join(part for part in (sheets.cell_text(cell) for cell in row) if part) for row in [tab.headers, *tab.rows]]
        found.update(read_me=True, notes=[line for line in lines if line][:_SHOWN_NOTES])
    return found


def _kept_report(job: MigrationJobRecord) -> dict[str, Any]:
    return {name: value for name, value in (job.report or {}).items() if name == "overlaps"}


async def _nothing_new(session: AsyncSession, job: MigrationJobRecord, now: datetime) -> None:
    """Everything's in already, so what it finished before still stands, and eligibility needn't run again."""
    earlier = (job.cursor or {}).get("last_finished_at")
    job.status, job.finished_at, job.stop_reason, job.updated_at = DONE, datetime.fromisoformat(earlier) if earlier else now, None, now
    job.report = {**(job.report or {}), "nothing_new": True}
    if not earlier:
        await _again_with_what_came_in(session, now)
    await session.commit()


def read_again(job: MigrationJobRecord) -> dict[str, Any]:
    """What a new read of the folder starts from: what's been imported stays known, and this round's choices don't."""
    earlier = job.cursor or {}
    kept = {name: earlier[name] for name in ("imported", "batch", "touched", "failed_seen") if name in earlier}
    return {**kept, "phase": LISTING, **({"last_finished_at": job.finished_at.isoformat()} if job.finished_at else {})}


def forget_batch(job: MigrationJobRecord, batch_id: uuid.UUID) -> None:
    """A file whose import was undone is a new file again."""
    cursor = dict(job.cursor or {})
    if cursor.get("imported"):
        cursor["imported"] = {file_id: item for file_id, item in cursor["imported"].items() if item.get("batch") != str(batch_id)}
        job.cursor = cursor


async def _list(session: AsyncSession, google: Workspace, job: MigrationJobRecord, state: MigrationSettingsRecord, now: datetime) -> None:
    folder = file_id_of(state.existing_folder_link)
    reader = state.existing_reader_id
    try:
        entries = await google.list_folder(reader, folder)
    except GoogleError as error:
        job.status, job.stop_reason, job.updated_at = STOPPED, f"Google wouldn't open that folder: {error} Check it's shared with the person who pasted the link, then resume.", now
        await session.commit()
        return
    reps = await _reps(session)
    imported = (job.cursor or {}).get("imported") or {}
    files = []
    for entry in entries:
        item: dict[str, Any] = {"id": entry.id, "name": entry.path, "mime": entry.mime, "modified": entry.modified, "rep_id": None, "tabs": [], "error": None}
        if not _readable({"mime": entry.mime, "name": entry.name}):
            item["error"] = "Not a sheet, so it's left out."
        elif entry.modified and (imported.get(entry.id) or {}).get("modified") == entry.modified:
            item["already_imported"] = True
        else:
            rep = _rep_in(entry.name, reps, entry.owner)
            item["rep_id"] = str(rep) if rep else None
            try:
                item["tabs"] = [_preview_tab(tab) for tab in await _tabs_of(google, reader, {"id": entry.id, "mime": entry.mime, "name": entry.name})]
            except GoogleError as error:
                item["error"] = f"Google wouldn't open it: {error}"
            except Exception as error:  # noqa: BLE001
                # A file that won't open is that file's problem. Its name is on the page, and the rest can still be read.
                item["error"] = str(error)[:200] or "It wouldn't open."
        files.append(item)
    usable = [item for item in files if item["tabs"]]
    # Says which reading of the folder this is, so a page still showing the one before can't import from it.
    job.report = {**_kept_report(job), "listing": uuid.uuid4().hex, "files": files, "file_count": len(usable), "tab_count": sum(len(item["tabs"]) for item in usable), "row_count": sum(tab["rows"] for item in usable for tab in item["tabs"])}
    if not usable and any(item.get("already_imported") for item in files):
        await _nothing_new(session, job, now)
        return
    job.status, job.cursor, job.updated_at = DRY_RUN_DONE, {**(job.cursor or {}), "phase": CHECKING}, now
    job.stop_reason = None if usable else "There are no sheets in that folder."
    await session.commit()


def _bump(job: MigrationJobRecord, tally: dict[str, int]) -> None:
    total = dict(job.counts or {})
    for name, value in tally.items():
        total[name] = int(total.get(name) or 0) + value
    job.counts = total


def _who(data: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(data.get(name) for name in ("first_name", "last_name", "email", "company", "deal_name"))


def _unmarked_are_mobiles(tab: sheets.Tab, mapping: dict[str, str | None]) -> bool:
    """A sheet that marks its direct lines ("d+...") means the rest of its phones are mobiles (handoff log, 2026-10-31)."""
    columns = [position for position, header in enumerate(tab.headers) if mapping.get(header) in ("phone", "phone_2")]
    return any(position < len(row) and _DIRECT_MARK.match(sheets.cell_text(row[position])) for row in tab.rows for position in columns)


async def _take_file(session: AsyncSession, job: MigrationJobRecord, batch: MigrationBatchRecord, context: dict[str, Any], entry: dict[str, Any], tabs: list[sheets.Tab], chosen: dict[str, Any], rep: UserRecord | None, now: datetime) -> uuid.UUID:
    """Each ticked tab, row by row. A rep's file keeps a rep's sheet's source and its own batch, so the accounts waiting for it stop waiting (spec 31.4, 31.7)."""
    if rep is not None:
        batch = await journal.open_batch(session, M2, f"{rep.name}: {entry['name']}", None, now)
        batch.rep_id = rep.id
        await session.commit()
    rep_id = rep.id if rep is not None else None
    # A row already waiting isn't added again. The same place in a sheet that's since changed is a different row. A row whose import was undone never happened, so it goes in like any other.
    waiting = {(item.tab, item.row_number): _who(item.data or {}) for item in (await session.scalars(select(_u).where(_u.file_name == entry["name"], _u.rep_id.is_not_distinct_from(rep_id), sheet_import.not_undone()))).all()}
    tally = existing_rows.Tally()
    roles = chosen.get("roles") or {}
    # Contacts first: they know each company's real domain, and an account list only has its name.
    for tab in sorted(tabs, key=lambda item: roles.get(item.name) == ACCOUNTS):
        mapping = chosen["tabs"].get(tab.name)
        role = roles.get(tab.name) or IMPORT
        if mapping is None or role == SKIP:
            continue
        where = {"source": sheet_import.SOURCE, "detail": None} if rep is not None else {"source": existing_rows.SOURCE, "detail": f"{entry['name']}/{tab.name}"}
        sheet = sheet_import.Sheet(session, batch, rep_id, rep.name if rep is not None else entry["name"], entry["name"], tab.name, context["companies"], context["index"], tally, now, role=role, **where)
        mobiles = _unmarked_are_mobiles(tab, mapping)
        rows = [sheet_import.read_row(tab.headers, list(values), mapping) for values in tab.rows]
        numbers = [tab.number_of(position) for position in range(len(rows))]
        existing_accounts.fill_blocks(sheet, rows, numbers, has_company_column=bool({"company", "domain"} & set(mapping.values())))
        for position, (row, number) in enumerate(zip(rows, numbers, strict=True)):
            if waiting.get((tab.name, number)) == _who(asdict(row)):
                continue
            if mobiles and row.phone and not row.mobile and not _DIRECT_MARK.match(row.phone):
                row.mobile, row.phone = row.phone, ""
            try:
                async with session.begin_nested():
                    take = existing_accounts.take_account if role == ACCOUNTS else existing_rows.take_row
                    await take(sheet, context["book"], row, number)
            except SQLAlchemyError as error:
                # One row the database won't take waits on the list, and the others still go in.
                logger.warning("An existing-data row failed: %s", type(error).__name__)
                sheet_import.hold(sheet, row, f"The database wouldn't take this row ({type(error).__name__})", number)
                tally.rows_failed += 1
                # The savepoint took back anything this row started, which may include the sourcing batch.
                context["book"].sourcing_batch_id = None
            if position % _COMMIT_EVERY == _COMMIT_EVERY - 1:
                await session.commit()
    numbers = asdict(tally)
    _bump(job, numbers)
    batch.counts = numbers if rep is not None else dict(job.counts or {})
    if rep is not None:
        sheets_job = await session.get(MigrationJobRecord, M2, with_for_update=True, populate_existing=True)
        _bump(sheets_job, {name: value for name, value in numbers.items() if name in sheet_import.Tally.__dataclass_fields__})
    await session.commit()
    return batch.id


async def _overlaps(session: AsyncSession, touched: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Accounts on more than one rep's sheet, for Rakesh. The CRM's owner stays the owner either way (handoff log, 2026-10-31)."""
    shared = [item for item in touched.values() if len(item["reps"]) > 1]
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name))).all()) if shared else {}
    return sorted(({"company": item["company"], "owner": names.get(uuid.UUID(item["owner_id"])) if item.get("owner_id") else None, "reps": sorted(item["reps"])} for item in shared), key=lambda item: item["company"].lower())


async def _again_with_what_came_in(session: AsyncSession, now: datetime) -> None:
    """Dedupe, history and eligibility run again, so they count the imported data (spec 31.16). What's stopped stays stopped until someone resumes it. The first time, this is what they've been waiting for."""
    state = await session.get(MigrationSettingsRecord, 1)
    state.sheets_in_at, state.updated_at = state.sheets_in_at or now, now
    for key in (M3, M4, M5):
        job = await session.get(MigrationJobRecord, key, with_for_update=True, populate_existing=True)
        if job.status != STOPPED:
            job.status, job.counts, job.cursor, job.finished_at, job.updated_at = NOT_STARTED, {}, {}, None, now


async def _import(session: AsyncSession, google: Workspace, job: MigrationJobRecord, state: MigrationSettingsRecord, now: datetime, deadline: float) -> None:
    cursor = dict(job.cursor or {})
    choices: dict[str, Any] = cursor.get("choices") or {}
    finished = set(cursor.get("finished") or [])
    problems: dict[str, str] = {}
    batch = await session.get(MigrationBatchRecord, cursor["batch"]) if cursor.get("batch") else None
    if batch is None or batch.status == "undone":
        batch = await journal.open_batch(session, M2B, "Existing data folder", state.existing_reader_id, now)
        job.cursor = {**cursor, "batch": str(batch.id)}
        await session.commit()
    context = {"companies": await load_companies(session), "index": Index(await load_people(session)), "book": await existing_rows.load_book(session)}
    for entry in (job.report or {}).get("files", []):
        if entry["id"] in finished or entry["id"] not in choices:
            continue
        if time.monotonic() > deadline:
            await session.commit()
            return
        chosen = choices[entry["id"]]
        try:
            tabs = await _tabs_of(google, state.existing_reader_id, entry)
        except GoogleError as error:
            problems[entry["name"]] = str(error)
            continue
        rep = await session.get(UserRecord, uuid.UUID(chosen["rep_id"])) if chosen.get("rep_id") else None
        went_into = await _take_file(session, job, batch, context, entry, tabs, chosen, rep, now)
        finished.add(entry["id"])
        imported = {**((job.cursor or {}).get("imported") or {}), entry["id"]: {"modified": entry.get("modified"), "batch": str(went_into)}}
        touched = dict((job.cursor or {}).get("touched") or {})
        for company_id, item in context["book"].touched.items():
            known = touched.setdefault(company_id, {**item, "reps": []})
            known["reps"] = sorted({*known["reps"], *item["reps"]})
        job.cursor = {**(job.cursor or {}), "finished": sorted(finished), "touched": touched, "imported": imported}
        job.report = {**(job.report or {}), "overlaps": await _overlaps(session, touched)}
        await session.commit()
    if problems:
        names = "; ".join(f"{name}: {why}" for name, why in problems.items())
        job.status, job.stop_reason, job.updated_at = STOPPED, f"These didn't import: {names[:600]} Resume to try them again.", now
        await session.commit()
        return
    # Rows that wouldn't go in might be accounts Beacon already has, so someone looks before prospecting can start. Resume carries on.
    failed = int((job.counts or {}).get("rows_failed") or 0)
    if failed > int((job.cursor or {}).get("failed_seen") or 0):
        job.cursor = {**(job.cursor or {}), "failed_seen": failed}
        job.status, job.stop_reason, job.updated_at = STOPPED, f"{failed} rows wouldn't go in, and they're on the waiting list with the reason. Read them, then resume.", now
        await session.commit()
        return
    job.status, job.finished_at, job.stop_reason, job.updated_at = DONE, now, None, now
    await _again_with_what_came_in(session, now)
    await session.commit()


async def run(session: AsyncSession, google: Workspace | None, state: MigrationSettingsRecord, now: datetime, deadline: float) -> None:
    job = await session.get(MigrationJobRecord, M2B, populate_existing=True)
    if job.status != RUNNING or not state.existing_folder_link:
        return
    if google is None or state.existing_reader_id is None:
        job.status, job.stop_reason, job.updated_at = STOPPED, "This server has no Google access to read the folder with.", now
        await session.commit()
        return
    phase = (job.cursor or {}).get("phase")
    if phase == IMPORTING:
        await _import(session, google, job, state, now, deadline)
    elif phase == CHECKING:
        # Stop all, then Resume, on a folder that's waiting to be checked. It goes on waiting.
        job.status, job.updated_at = DRY_RUN_DONE, now
        await session.commit()
    else:
        await _list(session, google, job, state, now)


def is_importing(job: MigrationJobRecord) -> bool:
    return job.status == RUNNING and (job.cursor or {}).get("phase") == IMPORTING
