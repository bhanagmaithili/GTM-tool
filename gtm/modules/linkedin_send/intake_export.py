"""The admin CSV of the intake log, live and archived rows together (Rakesh, 12 Nov 2026). Text cells that could be read as a spreadsheet formula are neutralised."""
from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import intake_archive
from gtm.modules.linkedin_send.models_log import LinkedInIntakeArchiveRecord as _A
from gtm.modules.linkedin_send.models_log import LinkedInIntakeLogRecord as _L
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

MAX_DAYS = 62
COLUMNS = ["received_at", "rep", "client_version", "endpoint", "list_kind", "request_id", "row_index", "name", "address", "headline", "label", "sent_days_ago", "verdict", "verdict_detail", "contact_id"]


def safe(value: object) -> str:
    """A text cell: a leading = + - @ (or tab or return) would run as a formula in a spreadsheet, so it is prefixed with an apostrophe."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def check(date_from: date, date_to: date) -> None:
    if date_to < date_from:
        raise Unprocessable("date_to is before date_from.")
    if (date_to - date_from).days + 1 > MAX_DAYS:
        raise Unprocessable(f"Ask for at most {MAX_DAYS} days at a time.")


MAX_ROWS = 250_000  # one request never holds more than this many rows: ask for a shorter period or one rep


async def build(session: AsyncSession, rep_id: uuid.UUID | None, date_from: date, date_to: date) -> str:
    """Archived rows first (one archive at a time), then the live ones, each in time order; the file is written as it goes, never the rows as objects all at once."""
    check(date_from, date_to)
    start, end = datetime.combine(date_from, time.min), datetime.combine(date_to, time.min) + timedelta(days=1)
    live_query = select(_L).where(_L.received_at >= start, _L.received_at < end).order_by(_L.received_at, _L.request_id, _L.row_index)
    archive_query = select(_A.id, _A.rep_user_id).where(_A.period_start <= date_to, _A.period_end >= date_from).order_by(_A.period_start, _A.created_at)
    if rep_id is not None:
        live_query, archive_query = live_query.where(_L.rep_user_id == rep_id), archive_query.where(_A.rep_user_id == rep_id)
    archives = (await session.execute(archive_query)).all()
    reps = {user_id for _, user_id in archives} | set((await session.scalars(select(_L.rep_user_id).where(_L.received_at >= start, _L.received_at < end, *((_L.rep_user_id == rep_id,) if rep_id else ())).distinct())).all())
    names = {str(user_id): name for user_id, name in (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(reps)))).all()} if reps else {}
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    count = 0

    def put(at: datetime, rep: object, version: object, endpoint: object, kind: object, request: object, index: object, payload: object, verdict: object, detail: object, contact: object) -> None:
        nonlocal count
        count += 1
        if count > MAX_ROWS:
            raise Unprocessable(f"That is more than {MAX_ROWS} rows: ask for a shorter period or one rep.")
        data = payload if isinstance(payload, dict) else {}
        days = data.get("sent_days_ago")
        writer.writerow([at.isoformat(), safe(names.get(str(rep), rep)), safe(version), endpoint, safe(kind), request, index, safe(data.get("name")), safe(data.get("address")), safe(data.get("headline")), safe(data.get("label")),
                         "" if days is None else days, verdict, safe(detail), contact or ""])  # fmt: skip

    for archive_id, _rep in archives:
        archive = await session.get(_A, archive_id)
        lines = sorted((line for line in intake_archive.unpack(archive.data) if start <= datetime.fromisoformat(line["received_at"]) < end), key=lambda line: (line["received_at"], line["request_id"], int(line["row_index"])))
        for line in lines:
            put(datetime.fromisoformat(line["received_at"]), line["rep_user_id"], line["client_version"], line["endpoint"], line["list_kind"], line["request_id"], line["row_index"], json.loads(line["payload"] or "{}"), line["verdict"], line["verdict_detail"], line["contact_id"])
        session.expunge(archive)  # the archive's bytes are not held on to
    async for row in await session.stream_scalars(live_query.execution_options(yield_per=2000)):
        put(row.received_at, row.rep_user_id, row.client_version, row.endpoint, row.list_kind, row.request_id, row.row_index, row.payload, row.verdict, row.verdict_detail, row.contact_id)
    return buffer.getvalue()
