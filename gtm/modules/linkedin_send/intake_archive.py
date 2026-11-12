"""The intake log's housekeeping, in the minute tick (Rakesh, 12 Nov 2026: archive every 15 days, automatic, so it isn't eating space).

Rows older than ARCHIVE_AFTER_DAYS move, one rep at a time and in small batches (at most BATCH rows, committed per batch, so the tick never holds a long transaction and a
backlog drains over several minutes), into ONE gzipped CSV in linkedin_intake_archive, and leave the live table in the same transaction. Archives older than KEEP_ARCHIVES_DAYS
are deleted (checked once an hour). A minute with nothing to do costs one indexed existence query.

DURABLE STORAGE: the app has no object storage or persistent volume (pods use emptyDir; deal files live in Postgres bytea), so an archive is a Postgres bytea row.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.models_log import LinkedInIntakeArchiveRecord as _A
from gtm.modules.linkedin_send.models_log import LinkedInIntakeLogRecord as _L

log = logging.getLogger(__name__)
ARCHIVE_AFTER_DAYS = 15
KEEP_ARCHIVES_DAYS = 90
BATCH = 5000
COLUMNS = ["received_at", "rep_user_id", "client_version", "endpoint", "list_kind", "request_id", "row_index", "payload", "verdict", "verdict_detail", "contact_id"]


def pack(rows: list[_L]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow([row.received_at.isoformat(), row.rep_user_id, row.client_version or "", row.endpoint, row.list_kind or "", row.request_id, row.row_index, json.dumps(row.payload, ensure_ascii=False, sort_keys=True), row.verdict, row.verdict_detail or "", row.contact_id or ""])
    return gzip.compress(buffer.getvalue().encode("utf-8"))


def unpack(data: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(gzip.decompress(data).decode("utf-8"))))


async def archive_old(session: AsyncSession, now: datetime) -> int:
    """Moves one batch for one rep, and on the hour drops old archives. Returns rows archived. Never raises: the minute's other work goes on."""
    try:
        async with session.begin_nested():
            moved = await _archive_batch(session, now)
            if now.minute == 0:
                await session.execute(delete(_A).where(_A.created_at < now - timedelta(days=KEEP_ARCHIVES_DAYS)))
        if moved or now.minute == 0:
            await session.commit()  # one batch per commit
        return moved
    except Exception:  # noqa: BLE001
        log.exception("couldn't archive the Watchtower intake log")
        return 0


async def _archive_batch(session: AsyncSession, now: datetime) -> int:
    cutoff = now - timedelta(days=ARCHIVE_AFTER_DAYS)
    rep_id = await session.scalar(select(_L.rep_user_id).where(_L.received_at < cutoff).limit(1))
    if rep_id is None:
        return 0
    rows = list((await session.scalars(select(_L).where(_L.rep_user_id == rep_id, _L.received_at < cutoff).order_by(_L.received_at, _L.row_index).limit(BATCH))).all())
    if not rows:
        return 0
    session.add(_A(rep_user_id=rep_id, period_start=rows[0].received_at.date(), period_end=rows[-1].received_at.date(), row_count=len(rows), data=pack(rows), created_at=now))
    await session.execute(delete(_L).where(_L.id.in_([row.id for row in rows])))
    return len(rows)
