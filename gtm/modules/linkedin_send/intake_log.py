"""The intake log: every row Watchtower posts, as posted, with the verdict the CRM gave it (Rakesh, 12 Nov 2026: "keep whatever Watchtower is sending you as a log").

Debugging only. It changes nothing about matching: a verdict is read off the matcher after each find(), and recording is one bulk INSERT in its own savepoint whose every
error is logged and swallowed, so it can never fail or slow an intake by more than that one statement. Conversations keep metadata only (counts, whether the rep sent
something new, the shape of the thread address): never message text or previews. Housekeeping is in intake_archive.py.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.models_log import LinkedInIntakeLogRecord as _L
from gtm.platform.types import utc_now_naive

log = logging.getLogger(__name__)
MATCHED, DROPPED, SUGGESTED, DUPLICATE, IGNORED = "matched", "dropped", "suggested", "duplicate", "ignored"
_TEXT_LIMIT = 300


@dataclass
class Row:
    payload: dict[str, Any]
    verdict: str
    detail: str | None = None
    contact_id: uuid.UUID | None = None
    list_kind: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def text(value: object) -> str | None:
    """As posted, cut to a sane length."""
    return str(value)[:_TEXT_LIMIT] if value not in (None, "") else None


def verdict_of(found: uuid.UUID | None, reason: str, seen: set[uuid.UUID] | None = None) -> tuple[str, str | None]:
    """(verdict, detail) for one find(). A person already matched earlier in the same post is a duplicate."""
    if found is not None:
        if seen is not None:
            if found in seen:
                return DUPLICATE, "same_person_in_post"
            seen.add(found)
        return MATCHED, reason or None
    return (SUGGESTED if reason == "suggested" else DROPPED), reason or None


def thread_shape(url: str | None) -> str:
    """Only the shape of a thread address: never the id."""
    value = (url or "").strip()
    if not value:
        return "none"
    return "thread_url" if "/messaging/thread/" in value else "other"


async def record(session: AsyncSession, rep_id: uuid.UUID, client: str | None, endpoint: str, rows: list[Row], *, at: datetime | None = None) -> None:
    """One bulk INSERT for the whole POST, in its own savepoint. Never raises."""
    if not rows:
        return
    try:
        now, request_id = at or utc_now_naive(), uuid.uuid4()
        values = [
            {"id": uuid.uuid4(), "received_at": now, "rep_user_id": rep_id, "client_version": (client or None) and client[:32], "endpoint": endpoint[:24], "list_kind": row.list_kind, "request_id": request_id,
             "row_index": index, "payload": row.payload, "verdict": row.verdict, "verdict_detail": (row.detail or None) and row.detail[:60], "contact_id": row.contact_id}
            for index, row in enumerate(rows)
        ]  # fmt: skip
        async with session.begin_nested():
            await session.execute(insert(_L).values(values))
    except Exception:  # noqa: BLE001
        log.exception("couldn't keep the Watchtower intake log")
