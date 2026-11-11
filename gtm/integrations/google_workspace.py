"""Google calls the deal cycle makes as a signed-in person: Drive, Sheets and Calendar (spec 33.14 to 33.16).

The tokens live in the classic app, so a ``TokenSource`` from there says who's who. Nothing here is logged with a token or a document's contents.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

from gtm.integrations.drive_share import DriveSharing

_TIMEOUT = 60.0
DRIVE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD = "https://www.googleapis.com/upload/drive/v3"
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
CALENDAR = "https://www.googleapis.com/calendar/v3"
DOC_MIME = "application/vnd.google-apps.document"
FOLDER_MIME = "application/vnd.google-apps.folder"
_CELLS = "properties(title),sheets(properties(title,sheetId),data(rowData(values(formattedValue,hyperlink,userEnteredValue(formulaValue),textFormatRuns(format(link(uri)))))))"
_NOT_FILES = ("application/vnd.google-apps.form", "application/vnd.google-apps.site", "application/vnd.google-apps.map", "application/vnd.google-apps.shortcut")
_GOOGLE_FILE_HOSTS = ("docs.google.com", "drive.google.com")


class GoogleError(Exception):
    """Google said no, or couldn't be reached. Never carries a token."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class TokenSource(Protocol):
    async def access_token(self, user_id: uuid.UUID) -> str: ...


@dataclass
class Cell:
    text: str = ""
    link: str | None = None
    formula: bool = False


@dataclass
class Tab:
    title: str
    rows: list[list[Cell]] = field(default_factory=list)
    sheet_id: int | None = None


@dataclass
class Sheet:
    title: str
    tabs: list[Tab] = field(default_factory=list)


@dataclass(frozen=True)
class DriveFile:
    id: str
    url: str
    modified_time: str | None = None


@dataclass(frozen=True)
class DriveBlob:
    """A Drive file's bytes, ready to attach. A Google Doc, Sheet or Slides file comes as a PDF."""

    name: str
    mime: str
    data: bytes


@dataclass(frozen=True)
class DriveEntry:
    """A file somewhere under a folder. Its path says where, for people reading a list of them."""

    id: str
    name: str
    mime: str
    path: str
    modified: str | None = None
    # The email of whoever's Drive the file is in.
    owner: str | None = None


@dataclass(frozen=True)
class CellNote:
    tab: str
    cell: str
    note: str


class Workspace(Protocol):
    async def modified_time(self, user_id: uuid.UUID, file_id: str) -> str | None: ...
    async def read_sheet(self, user_id: uuid.UUID, file_id: str) -> Sheet: ...
    async def link_opens(self, user_id: uuid.UUID, url: str) -> bool: ...
    async def list_folder(self, user_id: uuid.UUID, folder_id: str) -> list[DriveEntry]: ...
    async def download(self, user_id: uuid.UUID, file_id: str) -> bytes: ...
    async def fetch_for_attach(self, user_id: uuid.UUID, file_id: str, max_bytes: int) -> DriveBlob | None: ...
    async def copies_folder(self, user_id: uuid.UUID) -> str: ...
    async def upload_copy(self, user_id: uuid.UUID, name: str, mime: str, data: bytes, parent_id: str) -> tuple[str, str]: ...
    async def share_view_only(self, user_id: uuid.UUID, file_id: str, emails: list[str]) -> list[str]: ...
    async def trash_copy(self, user_id: uuid.UUID, file_id: str) -> None: ...
    async def create_folder(self, user_id: uuid.UUID, name: str, parent_id: str | None) -> DriveFile: ...
    async def share_with_editors(self, user_id: uuid.UUID, file_id: str, emails: list[str]) -> None: ...
    async def copy_file(self, user_id: uuid.UUID, file_id: str, name: str, parent_id: str | None) -> DriveFile: ...
    async def upload_doc(self, user_id: uuid.UUID, title: str, html: str, parent_id: str | None) -> DriveFile: ...
    async def replace_doc(self, user_id: uuid.UUID, file_id: str, html: str) -> None: ...
    async def export_text(self, user_id: uuid.UUID, file_id: str) -> str: ...
    async def write_cells(self, user_id: uuid.UUID, file_id: str, values: dict[str, Any]) -> None: ...
    async def add_notes(self, user_id: uuid.UUID, file_id: str, notes: list[CellNote]) -> None: ...
    async def free_busy(self, user_id: uuid.UUID, emails: list[str], start: datetime, end: datetime) -> dict[str, list[tuple[datetime, datetime]]]: ...
    async def save_event(self, user_id: uuid.UUID, event_id: str | None, body: dict[str, Any]) -> dict[str, Any]: ...


def checkable(url: str | None) -> bool:
    """Whether a link can be checked from here. A published Google Form (forms/d/e/...) opens only for someone signed in at
    beacon.li and has no Drive ID to ask about, so a check can't tell whether it works: it's never called broken."""
    parsed = urlparse((url or "").strip())
    return not (parsed.hostname == "docs.google.com" and parsed.path.startswith("/forms/d/e/"))


def file_id_of(url_or_id: str | None) -> str | None:
    """The Drive ID in a Google link, or the value itself when it already looks like one."""
    value = (url_or_id or "").strip()
    if not value:
        return None
    if "/" not in value and " " not in value:
        return value
    parsed = urlparse(value)
    parts = [part for part in parsed.path.split("/") if part]
    if "folders" in parts and parts.index("folders") + 1 < len(parts):
        return parts[parts.index("folders") + 1]
    if "d" in parts and parts.index("d") + 1 < len(parts):
        found = parts[parts.index("d") + 1]
        return None if found == "e" else found
    return None


def parse_cell(value: dict[str, Any]) -> Cell:
    link = value.get("hyperlink")
    if not link:
        for run in value.get("textFormatRuns") or []:
            link = ((run.get("format") or {}).get("link") or {}).get("uri")
            if link:
                break
    return Cell(text=str(value.get("formattedValue") or "").strip(), link=link or None, formula=bool((value.get("userEnteredValue") or {}).get("formulaValue")))


def parse_sheet(payload: dict[str, Any]) -> Sheet:
    tabs = []
    for sheet in payload.get("sheets") or []:
        properties = sheet.get("properties") or {}
        rows = [[parse_cell(value) for value in row.get("values") or []] for grid in sheet.get("data") or [] for row in grid.get("rowData") or []]
        tabs.append(Tab(title=str(properties.get("title") or ""), rows=rows, sheet_id=properties.get("sheetId")))
    return Sheet(title=str((payload.get("properties") or {}).get("title") or ""), tabs=tabs)


def cell_position(cell: str) -> tuple[int, int]:
    """A1 notation to zero-based (row, column)."""
    letters = "".join(ch for ch in cell if ch.isalpha()).upper()
    digits = "".join(ch for ch in cell if ch.isdigit())
    column = 0
    for letter in letters:
        column = column * 26 + ord(letter) - 64
    return int(digits) - 1, column - 1


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


def _iso(value: datetime) -> str:
    return value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def _multipart(metadata: dict[str, Any], html: str) -> tuple[bytes, str]:
    boundary = "beacon_deal_cycle_boundary"
    body = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(metadata)}\r\n"
        f"--{boundary}\r\nContent-Type: text/html; charset=UTF-8\r\n\r\n{html}\r\n--{boundary}--"
    )
    return body.encode(), f"multipart/related; boundary={boundary}"


class GoogleWorkspace(DriveSharing):
    def __init__(self, tokens: TokenSource, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._tokens, self._transport = tokens, transport

    async def _call(self, user_id: uuid.UUID, method: str, url: str, doing: str, **kwargs: Any) -> httpx.Response:
        token = await self._tokens.access_token(user_id)
        headers = {"Authorization": f"Bearer {token}", **kwargs.pop("headers", {})}
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT, transport=self._transport) as client:
                response = await client.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError as error:
            raise GoogleError(f"Google couldn't be reached while {doing}.") from error
        if response.status_code >= 400:
            raise GoogleError(f"Google refused {doing} ({response.status_code}).", status=response.status_code)
        return response

    async def modified_time(self, user_id: uuid.UUID, file_id: str) -> str | None:
        response = await self._call(user_id, "GET", f"{DRIVE}/files/{file_id}", "checking a file", params={"fields": "modifiedTime", "supportsAllDrives": "true"})
        return response.json().get("modifiedTime")

    async def read_sheet(self, user_id: uuid.UUID, file_id: str) -> Sheet:
        response = await self._call(user_id, "GET", f"{SHEETS}/{file_id}", "reading a sheet", params={"includeGridData": "true", "fields": _CELLS})
        return parse_sheet(response.json())

    async def link_opens(self, user_id: uuid.UUID, url: str) -> bool:
        """Whether someone at beacon.li can open it. Google files are asked about by ID, as their pages answer 200 with a sign-in form."""
        parsed = urlparse(url)
        file_id = file_id_of(url) if parsed.hostname in _GOOGLE_FILE_HOSTS else None
        if file_id:
            try:
                await self.modified_time(user_id, file_id)
                return True
            except GoogleError as error:
                if error.status in (401, 403, 404):
                    return False
                raise
        try:
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, transport=self._transport) as client:
                response = await client.get(url)
        except httpx.HTTPError:
            return False
        return response.status_code < 400

    async def list_folder(self, user_id: uuid.UUID, folder_id: str) -> list[DriveEntry]:
        """Every file under a folder, including its subfolders and what its shortcuts point at. Trashed ones aren't listed."""
        found: list[DriveEntry] = []
        waiting = [(folder_id, "")]
        seen = {folder_id}
        while waiting:
            current, prefix = waiting.pop(0)
            page_token = None
            while True:
                params = {"q": f"'{current}' in parents and trashed = false", "fields": "nextPageToken,files(id,name,mimeType,modifiedTime,owners(emailAddress),shortcutDetails(targetId,targetMimeType))", "pageSize": "200", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true", **({"pageToken": page_token} if page_token else {})}
                body = (await self._call(user_id, "GET", f"{DRIVE}/files", "listing a folder", params=params)).json()
                for item in body.get("files", []):
                    # A shortcut stands for the file it points at, under its own name.
                    target = item.get("shortcutDetails") or {}
                    file_id, mime = target.get("targetId") or item["id"], target.get("targetMimeType") or item.get("mimeType", "")
                    if file_id in seen:
                        continue
                    seen.add(file_id)
                    if mime == FOLDER_MIME:
                        waiting.append((file_id, f"{prefix}{item['name']}/"))
                    else:
                        details = await self._details(user_id, file_id) if target else item
                        owners = details.get("owners") or [{}]
                        found.append(DriveEntry(id=file_id, name=item["name"], mime=mime, path=f"{prefix}{item['name']}", modified=details.get("modifiedTime"), owner=owners[0].get("emailAddress")))
                page_token = body.get("nextPageToken")
                if not page_token:
                    break
        return found

    async def _details(self, user_id: uuid.UUID, file_id: str) -> dict[str, Any]:
        """When a shortcut's file last changed and whose it is. The shortcut's own time doesn't move with it, and the shortcut's owner is whoever made it."""
        response = await self._call(user_id, "GET", f"{DRIVE}/files/{file_id}", "reading a file's details", params={"fields": "modifiedTime,owners(emailAddress)", "supportsAllDrives": "true"})
        return response.json()

    async def download(self, user_id: uuid.UUID, file_id: str) -> bytes:
        response = await self._call(user_id, "GET", f"{DRIVE}/files/{file_id}", "reading a file", params={"alt": "media", "supportsAllDrives": "true"})
        return response.content

    async def fetch_for_attach(self, user_id: uuid.UUID, file_id: str, max_bytes: int) -> DriveBlob | None:
        """The file as bytes, or None when it can't be attached (not readable by this person, a folder or a form, too big): the caller then leaves it as a link."""
        try:
            info = (await self._call(user_id, "GET", f"{DRIVE}/files/{file_id}", "reading a file's details", params={"fields": "name,mimeType,size", "supportsAllDrives": "true"})).json()
            mime, name = info.get("mimeType") or "", info.get("name") or "file"
            if mime == FOLDER_MIME or mime in _NOT_FILES:
                return None
            if mime.startswith("application/vnd.google-apps."):
                data = (await self._call(user_id, "GET", f"{DRIVE}/files/{file_id}/export", "exporting a file as a PDF", params={"mimeType": "application/pdf"})).content
                name, mime = (name if name.lower().endswith(".pdf") else f"{name}.pdf"), "application/pdf"
            else:
                if int(info.get("size") or 0) > max_bytes:
                    return None
                data = await self.download(user_id, file_id)
        except GoogleError as error:
            if error.status in (400, 401, 403, 404):
                return None  # not theirs to read, gone, or too big for Google to export: it stays a link
            raise
        return DriveBlob(name=name, mime=mime, data=data) if len(data) <= max_bytes else None

    async def create_folder(self, user_id: uuid.UUID, name: str, parent_id: str | None) -> DriveFile:
        metadata = {"name": name, "mimeType": FOLDER_MIME, **({"parents": [parent_id]} if parent_id else {})}
        response = await self._call(user_id, "POST", f"{DRIVE}/files", "creating a folder", params={"fields": "id,webViewLink", "supportsAllDrives": "true"}, json=metadata)
        body = response.json()
        return DriveFile(id=body["id"], url=body.get("webViewLink", ""))

    async def share_with_editors(self, user_id: uuid.UUID, file_id: str, emails: list[str]) -> None:
        """Edit access, without an email to them each time a deal gets a folder."""
        for email in emails:
            await self._call(user_id, "POST", f"{DRIVE}/files/{file_id}/permissions", "sharing a folder", params={"sendNotificationEmail": "false", "supportsAllDrives": "true"}, json={"type": "user", "role": "writer", "emailAddress": email})

    async def copy_file(self, user_id: uuid.UUID, file_id: str, name: str, parent_id: str | None) -> DriveFile:
        metadata = {"name": name, **({"parents": [parent_id]} if parent_id else {})}
        response = await self._call(user_id, "POST", f"{DRIVE}/files/{file_id}/copy", "copying a file", params={"fields": "id,webViewLink,modifiedTime", "supportsAllDrives": "true"}, json=metadata)
        body = response.json()
        return DriveFile(id=body["id"], url=body.get("webViewLink", ""), modified_time=body.get("modifiedTime"))

    async def upload_doc(self, user_id: uuid.UUID, title: str, html: str, parent_id: str | None) -> DriveFile:
        """A Google Doc from HTML. Drive's import keeps images embedded in it, which is how rendered charts get in."""
        metadata = {"name": title, "mimeType": DOC_MIME, **({"parents": [parent_id]} if parent_id else {})}
        content, kind = _multipart(metadata, html)
        response = await self._call(
            user_id, "POST", f"{DRIVE_UPLOAD}/files", "creating a document", params={"uploadType": "multipart", "fields": "id,webViewLink,modifiedTime", "supportsAllDrives": "true"},
            content=content, headers={"Content-Type": kind},
        )  # fmt: skip
        body = response.json()
        return DriveFile(id=body["id"], url=body.get("webViewLink", ""), modified_time=body.get("modifiedTime"))

    async def replace_doc(self, user_id: uuid.UUID, file_id: str, html: str) -> None:
        await self._call(
            user_id, "PATCH", f"{DRIVE_UPLOAD}/files/{file_id}", "updating a document", params={"uploadType": "media", "supportsAllDrives": "true"},
            content=html.encode(), headers={"Content-Type": "text/html; charset=UTF-8"},
        )  # fmt: skip

    async def export_text(self, user_id: uuid.UUID, file_id: str) -> str:
        response = await self._call(user_id, "GET", f"{DRIVE}/files/{file_id}/export", "reading a document", params={"mimeType": "text/plain"})
        return response.text

    async def write_cells(self, user_id: uuid.UUID, file_id: str, values: dict[str, Any]) -> None:
        """Keyed by A1 range with its tab: ``'1. Inputs & Assumptions'!C6``."""
        if not values:
            return
        body = {"valueInputOption": "USER_ENTERED", "data": [{"range": where, "values": [[value]]} for where, value in values.items()]}
        await self._call(user_id, "POST", f"{SHEETS}/{file_id}/values:batchUpdate", "filling in a sheet", json=body)

    async def add_notes(self, user_id: uuid.UUID, file_id: str, notes: list[CellNote]) -> None:
        if not notes:
            return
        meta = await self._call(user_id, "GET", f"{SHEETS}/{file_id}", "reading a sheet", params={"fields": "sheets(properties(title,sheetId))"})
        ids = {(sheet.get("properties") or {}).get("title"): (sheet.get("properties") or {}).get("sheetId") for sheet in meta.json().get("sheets") or []}
        requests = []
        for note in notes:
            if note.tab not in ids:
                continue
            row, column = cell_position(note.cell)
            requests.append({"updateCells": {
                "range": {"sheetId": ids[note.tab], "startRowIndex": row, "endRowIndex": row + 1, "startColumnIndex": column, "endColumnIndex": column + 1},
                "rows": [{"values": [{"note": note.note}]}], "fields": "note",
            }})  # fmt: skip
        if requests:
            await self._call(user_id, "POST", f"{SHEETS}/{file_id}:batchUpdate", "adding notes to a sheet", json={"requests": requests})

    async def free_busy(self, user_id: uuid.UUID, emails: list[str], start: datetime, end: datetime) -> dict[str, list[tuple[datetime, datetime]]]:
        body = {"timeMin": _iso(start), "timeMax": _iso(end), "items": [{"id": email} for email in emails]}
        response = await self._call(user_id, "POST", f"{CALENDAR}/freeBusy", "checking calendars", json=body)
        calendars = response.json().get("calendars") or {}
        return {email: [(_utc(item["start"]), _utc(item["end"])) for item in (calendars.get(email) or {}).get("busy") or []] for email in emails}

    async def save_event(self, user_id: uuid.UUID, event_id: str | None, body: dict[str, Any]) -> dict[str, Any]:
        params = {"sendUpdates": "all", "conferenceDataVersion": "1"}
        if event_id:
            response = await self._call(user_id, "PATCH", f"{CALENDAR}/calendars/primary/events/{event_id}", "updating an invite", params=params, json=body)
        else:
            response = await self._call(user_id, "POST", f"{CALENDAR}/calendars/primary/events", "sending an invite", params=params, json=body)
        return response.json()
