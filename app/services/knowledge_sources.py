"""Fetching team knowledge sources from Google for /api/v2's knowledge module.

gtm never imports this app, so Google access for team knowledge lives here: a source is fetched with
the connected Google account of whoever clicked Add or Refresh (or, on the scheduled re-sync, whoever
added it), then stored through gtm's knowledge service, which cuts it into searchable passages.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.google_docs import DRIVE_SCOPE
from app.clients.google_drive import fetch_knowledge_file
from app.config import settings
from app.services.email_connections import all_connections_stmt
from app.services.text_extraction import extract_text
from gtm.modules.knowledge import service as knowledge
from gtm.modules.knowledge.models import SourceRecord

logger = logging.getLogger(__name__)

NO_GOOGLE = ("Connect your Google account in Settings → Email & calendar (it needs Drive access) so the CRM can read this file, "
             "or paste its text instead.")  # fmt: skip
NO_ACCESS = "Google says {accounts} can't open this file. Share it with that account, or paste its text instead."
FAILED = "The CRM couldn't fetch this file just now. Try Refresh in a few minutes, or paste its text instead."


def _has_drive(token_data: object) -> bool:
    scopes = token_data.get("scopes", []) if isinstance(token_data, dict) else []
    return any(DRIVE_SCOPE in str(scope) for scope in (scopes if isinstance(scopes, list) else [scopes]))


def _modified(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def _as_drive(value: datetime | None) -> str | None:
    """The stored time as Drive writes modifiedTime ("2026-10-27T10:15:30.123Z"), to ask whether the file changed since."""
    if value is None:
        return None
    utc = value.astimezone(timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


async def fetch_source(session: AsyncSession, source: SourceRecord, *, user_id: UUID | None, force: bool = False) -> str:
    """Fetch one Google source with that person's connected accounts. Returns "fetched", "unchanged" or "error"."""
    connections = (await session.execute(all_connections_stmt(user_id))).scalars().all() if user_id else []
    usable = [c for c in connections if _has_drive(c.token_data)]
    if not usable:
        await knowledge.store_problem(session, source.id, NO_GOOGLE)
        return "error"
    known = None if force or source.status != "ready" else _as_drive(source.remote_modified_at)
    refused: list[str] = []
    for connection in usable:
        try:
            found = await fetch_knowledge_file(file_id=source.remote_id or "", token_data=connection.token_data, client_id=settings.gmail_client_id,
                                               client_secret=settings.gmail_client_secret, known_modified=known)  # fmt: skip
        except Exception:  # noqa: BLE001 - one mailbox failing shouldn't stop the next from trying
            logger.exception("knowledge source %s: fetch with %s failed", source.id, connection.email_address)
            continue
        if found.updated_token is not connection.token_data:
            connection.token_data = found.updated_token
            session.add(connection)
        if found.status:
            refused.append(connection.email_address)
            continue
        if found.data is None:
            await knowledge.store_fetched(session, source.id, None, _modified(found.modified_time))
            return "unchanged"
        content = extract_text(found.data, found.mime_type, found.name)
        await knowledge.store_fetched(session, source.id, content, _modified(found.modified_time))
        return "fetched"
    await knowledge.store_problem(session, source.id, NO_ACCESS.format(accounts=" or ".join(refused)) if refused else FAILED)
    return "error"


async def resync_all(session: AsyncSession) -> dict[str, int]:
    """Fetch pending Google sources and re-fetch any that changed, each with the account of whoever added it."""
    counts = {"fetched": 0, "unchanged": 0, "error": 0}
    for source in await knowledge.google_sources(session):
        outcome = await fetch_source(session, source, user_id=source.added_by_id)
        counts[outcome] += 1
    return counts
