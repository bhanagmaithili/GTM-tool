"""A Drive file that is too big to attach goes as a copy shared with exactly the people on the email (Rakesh, 12 Nov 2026).

The copy is the rep's own upload in one folder of their Drive, shared view only by email address (never "anyone with the link"), with no email from Google. One copy per send,
shared with that send's To and Cc: they already see each other's addresses on the email, so the copy shows them nothing new. If Google won't share with one of them, the original link stays."""
from __future__ import annotations

import uuid
from typing import Any

from gtm.integrations.google_workspace import GoogleError, Workspace

COPY_MAX = 100 * 1024 * 1024


def people(addresses: list[str], sender: str | None) -> list[str]:
    """Who the copy is shared with: the To and Cc, each once, in lower case, and never the sender (it is already theirs)."""
    own = (sender or "").strip().lower()
    return [one for one in dict.fromkeys(a.strip().lower() for a in addresses if a and a.strip()) if one != own]


async def make(google: Workspace, user_id: uuid.UUID, left: list[tuple[str, dict[str, Any]]], addresses: list[str], sender: str | None = None) -> tuple[dict[str, str], list[str]]:
    """The link to use in place of each original link, and a plain note for each file that stays a link. A copy that couldn't be shared with everyone is trashed."""
    recipients = people(addresses, sender)
    swap: dict[str, str] = {}
    notes: list[str] = []
    folder: str | None = None
    for file_id, item in left:
        url = str(item.get("url") or "")
        if not url or url in swap:
            continue
        blob = await google.fetch_for_attach(user_id, file_id, COPY_MAX)
        if blob is None:
            continue
        copy_id = None
        try:
            folder = folder or await google.copies_folder(user_id)
            copy_id, link = await google.upload_copy(user_id, blob.name, blob.mime, blob.data, folder)
            refused = await google.share_view_only(user_id, copy_id, recipients)
        except GoogleError as error:
            await _trash(google, user_id, copy_id)
            notes.append(f'"{item.get("name") or blob.name}" stays a link to the original: Google refused the copy ({error.status or "no answer"}).')
            continue
        if refused or not link:
            await _trash(google, user_id, copy_id)
            notes.append(f'"{item.get("name") or blob.name}" stays a link to the original: Google would not share a copy with {", ".join(refused) or "them"}.')
            continue
        swap[url] = link
    return swap, notes


async def _trash(google: Workspace, user_id: uuid.UUID, copy_id: str | None) -> None:
    if copy_id is None:
        return
    try:
        await google.trash_copy(user_id, copy_id)
    except GoogleError:
        pass  # the trash itself failed: the copy stays shared with those Google accepted, and the draft note says the original link was kept


def swapped(text: str, swap: dict[str, str]) -> str:
    for old, new in swap.items():
        text = text.replace(old, new)
    return text
