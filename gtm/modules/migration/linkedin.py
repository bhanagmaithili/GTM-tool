"""M9 (spec 31.12): each rep's existing LinkedIn relationships, from HeyReach where they've connected it and their own logs otherwise. Only reads from HeyReach."""
from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.heyreach import HeyReach, HeyReachError
from gtm.modules.migration import journal
from gtm.modules.migration.matching import Index, load_people, slug_of
from gtm.modules.migration.models import MigrationBatchRecord, MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.vocabulary import DONE, DRAFTS_AT, M1, M9, NOT_STARTED, RUNNING, STOPPED
from gtm.modules.outreach.models import ContactLinkedInLinkRecord
from gtm.platform.identity import UserRecord
from gtm.platform.secrets import unseal

logger = logging.getLogger(__name__)
_RANK = {"none": 0, "unknown": 0, "pending": 1, "connected": 2, "messaged": 3, "replied": 4}
_l = ContactLinkedInLinkRecord
_LOGS = text(
    """
    SELECT a.contact_id, a.created_by_id, max(a.created_at) AS last_at, bool_or(lower(coalesce(a.content, '')) LIKE '%repl%') AS replied, bool_or(lower(coalesce(a.content, '')) LIKE '%accept%' OR lower(coalesce(a.content, '')) LIKE '%connected%') AS connected,
           bool_and(lower(coalesce(a.content, '')) LIKE '%request%' OR lower(coalesce(a.content, '')) LIKE '%connection%') AS only_requests
    FROM activities a JOIN contacts c ON c.id = a.contact_id JOIN users u ON u.id = a.created_by_id
    WHERE a.type = 'linkedin' GROUP BY a.contact_id, a.created_by_id
    """
)


class LinkedInSource(Protocol):
    async def connections(self, sender_id: str, page: int) -> tuple[list[dict[str, Any]], bool]: ...
    async def conversations(self, sender_id: str, offset: int) -> tuple[list[dict[str, Any]], bool]: ...


def source_of(state: MigrationSettingsRecord) -> LinkedInSource | None:
    key = unseal(state.heyreach_key_sealed) if state.heyreach_key_sealed else None
    return HeyReach(key) if key else None


def _when(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(UTC).replace(tzinfo=None) if value else None
    except ValueError:
        return None


async def upsert(session: AsyncSession, batch: MigrationBatchRecord, contact_id: uuid.UUID, user_id: uuid.UUID, status: str, source: str, now: datetime, *, connected_at: datetime | None = None, last_message_at: datetime | None = None) -> bool:
    """Only ever forward: a later import doesn't take someone from replied back to connected."""
    row = await session.scalar(select(_l).where(_l.contact_id == contact_id, _l.user_id == user_id))
    if row is None:
        await journal.insert_row(session, batch, "contact_linkedin_link", {"id": str(uuid.uuid4()), "contact_id": str(contact_id), "user_id": str(user_id), "status": status, "source": source, "connected_at": connected_at.isoformat() if connected_at else None, "last_message_at": last_message_at.isoformat() if last_message_at else None, "updated_at": now.isoformat()}, now=now)
        return True
    changes: dict[str, Any] = {}
    if _RANK[status] > _RANK[row.status]:
        changes.update(status=status, source=source)
    if last_message_at and (row.last_message_at is None or last_message_at > row.last_message_at):
        changes["last_message_at"] = last_message_at.isoformat()
    if connected_at and row.connected_at is None:
        changes["connected_at"] = connected_at.isoformat()
    if changes:
        await journal.update_row(session, batch, "contact_linkedin_link", {"id": str(row.id)}, {**changes, "updated_at": now.isoformat()}, now)
        await session.refresh(row)
    return bool(changes)


async def import_sender(session: AsyncSession, batch: MigrationBatchRecord, job: MigrationJobRecord, source: LinkedInSource, index: Index, user: UserRecord, now: datetime, deadline: float) -> bool:
    """One rep's connections, then their conversations, page by page. False if the time ran out, and the next tick carries on from there."""
    cursor = dict(job.cursor or {})
    state = dict((cursor.get("senders") or {}).get(str(user.id)) or {"page": 0, "offset": 0, "stage": "connections"})
    tally = {"links": 0, "unmatched": 0}

    def contact_of(url: Any) -> uuid.UUID | None:
        found = index.by_slug.get(slug_of(url)) if slug_of(url) else None
        tally["unmatched"] += found is None
        return found.id if found else None

    while time.monotonic() < deadline:
        if state["stage"] == "connections":
            items, more = await source.connections(user.heyreach_sender_id, state["page"])
            for item in items:
                contact_id = contact_of(item.get("profileUrl") or item.get("linkedin_id"))
                if contact_id:
                    tally["links"] += await upsert(session, batch, contact_id, user.id, "connected", "heyreach", now)
            state = {**state, "page": state["page"] + 1} if more else {**state, "stage": "conversations"}
        else:
            items, more = await source.conversations(user.heyreach_sender_id, state["offset"])
            for item in items:
                profile = item.get("correspondentProfile") if isinstance(item.get("correspondentProfile"), dict) else {}
                contact_id = contact_of(profile.get("profileUrl"))
                if contact_id:
                    theirs = str(item.get("lastMessageSender") or "").upper() in ("CORRESPONDENT", "THEM", "LEAD")
                    tally["links"] += await upsert(session, batch, contact_id, user.id, "replied" if theirs else "messaged", "heyreach", now, last_message_at=_when(item.get("lastMessageAt")))
            if not more:
                state["stage"] = "done"
            state["offset"] += len(items)
        senders = dict(cursor.get("senders") or {})
        # A copy: changing what's already stored in place wouldn't count as a change, and wouldn't be saved.
        senders[str(user.id)] = dict(state)
        cursor["senders"] = senders
        job.cursor = dict(cursor)
        job.counts = {**(job.counts or {}), "links": int((job.counts or {}).get("links") or 0) + tally["links"], "not_in_crm": int((job.counts or {}).get("not_in_crm") or 0) + tally["unmatched"]}
        tally = {"links": 0, "unmatched": 0}
        await session.commit()
        if state["stage"] == "done":
            return True
    return False


async def fill_from_logs(session: AsyncSession, batch: MigrationBatchRecord, now: datetime) -> int:
    """A rep's manual LinkedIn logs, where HeyReach has nothing (spec 31.12)."""
    added = 0
    for row in (await session.execute(_LOGS)).all():
        status = "replied" if row.replied else "connected" if row.connected else "pending" if row.only_requests else "messaged"
        added += await upsert(session, batch, row.contact_id, row.created_by_id, status, "manual_log", now, last_message_at=row.last_at if status in ("replied", "messaged") else None)
    return added


async def run_mapping(session: AsyncSession, state: MigrationSettingsRecord, source: LinkedInSource | None, now: datetime, deadline: float) -> None:
    """Each rep as they connect, until the drafts go out on Sunday night, and any who connect after that still get picked up."""
    job = await session.get(MigrationJobRecord, M9, populate_existing=True)
    first = await session.get(MigrationJobRecord, M1, populate_existing=True)
    if first.status != DONE or job.status == STOPPED:
        return
    if job.status == NOT_STARTED:
        job.status, job.started_at, job.updated_at = RUNNING, now, now
    cursor = dict(job.cursor or {})
    batch = await session.get(MigrationBatchRecord, cursor["batch"]) if cursor.get("batch") else None
    if batch is None or batch.status == "undone":
        batch = await journal.open_batch(session, M9, "LinkedIn mapping", None, now)
        job.cursor = {**cursor, "batch": str(batch.id), "logs_done": False}
    if not (job.cursor or {}).get("logs_done"):
        job.counts = {**(job.counts or {}), "from_logs": await fill_from_logs(session, batch, now)}
        job.cursor = {**(job.cursor or {}), "logs_done": True}
        await session.commit()
    senders = (await session.scalars(select(UserRecord).where(UserRecord.heyreach_sender_id.is_not(None), UserRecord.is_active.is_(True)))).all()
    if source is not None:
        index = Index(await load_people(session))
        for user in senders:
            progress = ((job.cursor or {}).get("senders") or {}).get(str(user.id)) or {}
            if progress.get("stage") == "done":
                continue
            try:
                if not await import_sender(session, batch, job, source, index, user, now, deadline):
                    return
            except HeyReachError as error:
                await session.rollback()
                logger.warning("Reading HeyReach failed: %s", error)
                job = await session.get(MigrationJobRecord, M9, populate_existing=True)
                job.stop_reason = f"Waiting: {error}"
                await session.commit()
                return
    job.report = {"senders": len(senders), "manual_only": await session.scalar(text("SELECT count(*) FROM users WHERE is_active AND role IN ('ae', 'sdr') AND heyreach_sender_id IS NULL")), "api_key_set": source is not None}
    job.stop_reason = None
    if now >= DRAFTS_AT and job.status == RUNNING:
        job.status, job.finished_at = DONE, now
    job.updated_at = now
    await session.commit()
