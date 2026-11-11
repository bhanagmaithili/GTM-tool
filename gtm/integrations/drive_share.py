"""Shared copies of Drive files for a nudge email (Rakesh, 12 Nov 2026).

Uses only drive.file (files the CRM made itself) and drive.readonly (reading the original), so no one re-consents. The copy is made by downloading the file and uploading
it again, which Google counts as the CRM's own file, and it is shared view only with the exact addresses on the email, never with a link anyone can open."""
from __future__ import annotations

import json
import uuid
from typing import Any

FOLDER_NAME = "Beacon CRM shared copies"
_DRIVE = "https://www.googleapis.com/drive/v3"
_UPLOAD = "https://www.googleapis.com/upload/drive/v3"
_FOLDER_MIME = "application/vnd.google-apps.folder"


def _multipart(metadata: dict[str, Any], mime: str, data: bytes) -> tuple[bytes, str]:
    boundary = "beacon_shared_copy_boundary"
    head = f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(metadata)}\r\n--{boundary}\r\nContent-Type: {mime}\r\n\r\n".encode()
    return head + data + f"\r\n--{boundary}--".encode(), f"multipart/related; boundary={boundary}"


class DriveSharing:
    """Mixed into GoogleWorkspace: needs its ``_call``."""

    async def copies_folder(self, user_id: uuid.UUID) -> str:
        """The one folder in the rep's Drive that holds these copies (drive.file sees only what the CRM made, so this finds its own)."""
        query = f"name = '{FOLDER_NAME}' and mimeType = '{_FOLDER_MIME}' and trashed = false"
        found = (await self._call(user_id, "GET", f"{_DRIVE}/files", "looking for the copies folder", params={"q": query, "fields": "files(id)", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})).json().get("files") or []  # type: ignore[attr-defined]
        if found:
            return str(found[0]["id"])
        made = (await self._call(user_id, "POST", f"{_DRIVE}/files", "making the copies folder", params={"fields": "id"}, json={"name": FOLDER_NAME, "mimeType": _FOLDER_MIME})).json()  # type: ignore[attr-defined]
        return str(made["id"])

    async def upload_copy(self, user_id: uuid.UUID, name: str, mime: str, data: bytes, parent_id: str) -> tuple[str, str]:
        """A new file from bytes: its id and its link."""
        content, kind = _multipart({"name": name, "parents": [parent_id]}, mime, data)
        body = (await self._call(user_id, "POST", f"{_UPLOAD}/files", "uploading a copy", params={"uploadType": "multipart", "fields": "id,webViewLink", "supportsAllDrives": "true"}, content=content, headers={"Content-Type": kind})).json()  # type: ignore[attr-defined]
        return str(body["id"]), str(body.get("webViewLink") or "")

    async def share_view_only(self, user_id: uuid.UUID, file_id: str, emails: list[str]) -> list[str]:
        """View access for exactly these addresses, with no email from Google. Returns the addresses Google would not share with (for instance no Google account behind them)."""
        from gtm.integrations.google_workspace import GoogleError

        refused: list[str] = []
        for email in emails:
            try:
                await self._call(user_id, "POST", f"{_DRIVE}/files/{file_id}/permissions", "sharing a copy", params={"sendNotificationEmail": "false", "supportsAllDrives": "true"}, json={"type": "user", "role": "reader", "emailAddress": email})  # type: ignore[attr-defined]
            except GoogleError as error:
                if error.status not in (400, 403):
                    raise
                refused.append(email)
        try:
            await self._call(user_id, "PATCH", f"{_DRIVE}/files/{file_id}", "locking a copy's sharing", params={"supportsAllDrives": "true"}, json={"writersCanShare": False})  # type: ignore[attr-defined]
        except GoogleError:
            pass  # nobody but the owner can write it, so there is nothing to lock
        return refused

    async def trash_copy(self, user_id: uuid.UUID, file_id: str) -> None:
        """Take a copy the CRM made off everyone it was shared with (a failed share must not leave one behind)."""
        await self._call(user_id, "PATCH", f"{_DRIVE}/files/{file_id}", "trashing a copy", params={"supportsAllDrives": "true"}, json={"trashed": True})  # type: ignore[attr-defined]
