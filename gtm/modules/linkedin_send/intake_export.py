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


async def build(session: AsyncSession, rep_id: uuid.UUID | None, date_from: date, date_to: date) -> str:
    check(date_from, date_to)
    start, end = datetime.combine(date_from, time.min), datetime.combine(date_to, time.min) + timedelta(days=1)
    live_query = select(_L).where(_L.received_at >= start, _L.received_at < end)
    archive_query = select(_A).where(_A.period_start <= date_to, _A.period_end >= date_from)
    if rep_id is not None:
        live_query, archive_query = live_query.where(_L.rep_user_id == rep_id), archive_query.where(_A.rep_user_id == rep_id)
    items: list[dict[str, object]] = []
    for row in (await session.scalars(live_query)).all():
        items.append({"received_at": row.received_at, "rep": row.rep_user_id, "client_version": row.client_version, "endpoint": row.endpoint, "list_kind": row.list_kind, "request_id": row.request_id, "row_index": row.row_index,
                      "payload": row.payload, "verdict": row.verdict, "verdict_detail": row.verdict_detail, "contact_id": row.contact_id})  # fmt: skip
    for archive in (await session.scalars(archive_query)).all():
        for line in intake_archive.unpack(archive.data):
            at = datetime.fromisoformat(line["received_at"])
            if start <= at < end:
                items.append({"received_at": at, "rep": line["rep_user_id"], "client_version": line["client_version"], "endpoint": line["endpoint"], "list_kind": line["list_kind"], "request_id": line["request_id"],
                              "row_index": line["row_index"], "payload": json.loads(line["payload"] or "{}"), "verdict": line["verdict"], "verdict_detail": line["verdict_detail"], "contact_id": line["contact_id"]})  # fmt: skip
    names = {str(user_id): name for user_id, name in (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({uuid.UUID(str(item["rep"])) for item in items})))).all()} if items else {}
    items.sort(key=lambda item: (item["received_at"], str(item["request_id"]), int(item["row_index"])))  # type: ignore[arg-type]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for item in items:
        payload = item["payload"] if isinstance(item["payload"], dict) else {}
        days = payload.get("sent_days_ago")
        writer.writerow([
            item["received_at"].isoformat(), safe(names.get(str(item["rep"]), item["rep"])), safe(item["client_version"]), item["endpoint"], safe(item["list_kind"]), item["request_id"], item["row_index"],
            safe(payload.get("name")), safe(payload.get("address")), safe(payload.get("headline")), safe(payload.get("label")), "" if days is None else days, item["verdict"], safe(item["verdict_detail"]), item["contact_id"] or "",
        ])  # fmt: skip
    return buffer.getvalue()
