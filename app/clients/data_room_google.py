"""Google calls for reading the Data room for Zippy (app/services/data_room_knowledge.py).

A Data room item is usually a published Google Sheet that lists the team's decks, docs and videos, one per row, with
links. A published link (".../spreadsheets/d/e/2PACX-.../pubhtml") isn't a Drive file id, and when it's published to
beacon.li only, nothing outside a signed-in browser can open it; so the sheet is found in Drive by its name, then
read through the Sheets API, which keeps each cell's link (a CSV export drops them).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

from app.clients.google_drive import DRIVE_API_BASE, _ensure_token

SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
CELL_FIELDS = "properties(title),sheets(properties(title),data(rowData(values(formattedValue,hyperlink,textFormatRuns(format(link(uri)))))))"


@dataclass
class Cell:
    text: str
    links: list[str] = field(default_factory=list)


@dataclass
class SheetTab:
    title: str
    rows: list[list[Cell]]


@dataclass
class SheetRead:
    status: int  # 0 when read; Google's HTTP status when it refused
    updated_token: dict
    title: str = ""
    tabs: list[SheetTab] = field(default_factory=list)


@dataclass
class FileMeta:
    status: int
    updated_token: dict
    name: str = ""
    mime_type: str = ""
    size: Optional[int] = None


def _cell(value: dict[str, Any]) -> Cell:
    links = [value["hyperlink"]] if value.get("hyperlink") else []
    for run in value.get("textFormatRuns") or []:
        uri = ((run.get("format") or {}).get("link") or {}).get("uri")
        if uri and uri not in links:
            links.append(uri)
    return Cell(text=str(value.get("formattedValue") or "").strip(), links=links)


def parse_sheet(payload: dict[str, Any]) -> tuple[str, list[SheetTab]]:
    tabs = []
    for sheet in payload.get("sheets") or []:
        rows: list[list[Cell]] = []
        for grid in sheet.get("data") or []:
            for row in grid.get("rowData") or []:
                rows.append([_cell(value) for value in row.get("values") or []])
        tabs.append(SheetTab(title=str((sheet.get("properties") or {}).get("title") or ""), rows=rows))
    return str((payload.get("properties") or {}).get("title") or ""), tabs


@dataclass
class Found:
    status: int  # 0 when at least one sheet has the name; 404 when none does
    updated_token: dict
    files: list[dict[str, str]] = field(default_factory=list)


async def find_sheets_named(*, name: str, token_data: dict, client_id: str, client_secret: str) -> Found:
    """Spreadsheets this account can open with exactly this name (Drive's search), newest first."""
    access_token, updated = await _ensure_token(token_data, client_id, client_secret)
    query = "name = '{}' and mimeType = '{}' and trashed = false".format(name.replace("\\", "\\\\").replace("'", "\\'"), SHEET_MIME)
    async with httpx.AsyncClient(timeout=30) as http:
        resp = await http.get(f"{DRIVE_API_BASE}/files", headers={"Authorization": f"Bearer {access_token}"}, params={
            "q": query, "fields": "files(id,name,modifiedTime)", "orderBy": "modifiedTime desc", "pageSize": 10,
            "supportsAllDrives": "true", "includeItemsFromAllDrives": "true",
        })  # fmt: skip
    if resp.status_code in {401, 403, 404}:
        return Found(status=resp.status_code, updated_token=updated)
    resp.raise_for_status()
    files = list(resp.json().get("files") or [])
    return Found(status=0 if files else 404, updated_token=updated, files=files)


async def read_sheet(*, file_id: str, token_data: dict, client_id: str, client_secret: str) -> SheetRead:
    """Every tab's rows, each cell's text and links."""
    access_token, updated = await _ensure_token(token_data, client_id, client_secret)
    async with httpx.AsyncClient(timeout=60) as http:
        resp = await http.get(f"{SHEETS_API}/{file_id}", headers={"Authorization": f"Bearer {access_token}"},
                              params={"includeGridData": "true", "fields": CELL_FIELDS})  # fmt: skip
    if resp.status_code in {400, 401, 403, 404}:
        return SheetRead(status=resp.status_code, updated_token=updated)
    resp.raise_for_status()
    title, tabs = parse_sheet(resp.json())
    return SheetRead(status=0, updated_token=updated, title=title, tabs=tabs)


async def file_meta(*, file_id: str, token_data: dict, client_id: str, client_secret: str) -> FileMeta:
    """A Drive file's name, type and size, to decide whether to read it before downloading anything."""
    access_token, updated = await _ensure_token(token_data, client_id, client_secret)
    async with httpx.AsyncClient(timeout=30) as http:
        resp = await http.get(f"{DRIVE_API_BASE}/files/{file_id}", headers={"Authorization": f"Bearer {access_token}"},
                              params={"fields": "name,mimeType,size", "supportsAllDrives": "true"})  # fmt: skip
    if resp.status_code in {401, 403, 404}:
        return FileMeta(status=resp.status_code, updated_token=updated)
    resp.raise_for_status()
    info = resp.json()
    size = info.get("size")
    return FileMeta(status=0, updated_token=updated, name=info.get("name", ""), mime_type=info.get("mimeType", ""), size=int(size) if size else None)
