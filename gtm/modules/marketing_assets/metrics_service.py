"""Asset and author metrics: uploads matched by address, weekly manual numbers, the weekly series and the summary. Marketing roles and admins only."""
from __future__ import annotations

import re
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets import metrics_parse as mp
from gtm.modules.marketing_assets.metrics_models import (
    SOURCES,
    AssetMetric,
    AssetMetricUpload,
    AssetSummary,
    AuthorSummary,
    InboundMessages,
    MetricPoint,
    MetricsSummary,
    MetricSeries,
    MetricUploadResult,
    MetricWrite,
    SummaryMetric,
    UnmatchedRow,
)
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_assets.service import get, require_marketing
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable

MAX_BYTES = 5 * 1024 * 1024
AVERAGED = {"ctr", "position", "engagement_rate"}  # summed over weeks they would mean nothing: the summary averages them
Key = tuple[uuid.UUID | None, uuid.UUID | None, date, str, str]


def _clean_metric(name: str) -> str:
    metric = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:60]
    if not metric:
        raise Unprocessable("A metric needs a name made of letters or numbers.")
    return metric


def _source(source: str) -> str:
    if source not in SOURCES:
        raise Unprocessable("Pick one of: " + ", ".join(SOURCES) + ".")
    return source


async def upsert_many(session: AsyncSession, entries: list[dict[str, Any]], by: uuid.UUID | None) -> int:
    """Write each (asset, author, week, source, metric) once: a row that is there is changed, never added again. Returns how many were written."""
    if not entries:
        return 0
    assets = {e["asset_id"] for e in entries if e["asset_id"]}
    authors = {e["author_id"] for e in entries if e["author_id"]}
    clauses = [AssetMetric.asset_id.in_(assets)] if assets else []
    if authors:
        clauses.append(AssetMetric.author_id.in_(authors))
    if any(e["asset_id"] is None and e["author_id"] is None for e in entries):
        raise Unprocessable("Numbers belong to an asset or an author.")
    existing: dict[Key, AssetMetric] = {}
    rows = await session.scalars(select(AssetMetric).where(or_(*clauses), AssetMetric.week_start.in_({e["week_start"] for e in entries}), AssetMetric.source.in_({e["source"] for e in entries})))
    for row in rows:
        existing[(row.asset_id, row.author_id, row.week_start, row.source, row.metric)] = row
    for e in entries:
        key = (e["asset_id"], e["author_id"], e["week_start"], e["source"], e["metric"])
        if row := existing.get(key):
            row.value, row.upload_id, row.note = e["value"], e.get("upload_id"), e.get("note", row.note)
        else:
            row = AssetMetric(id=uuid.uuid4(), created_by_id=by, **{k: e.get(k) for k in ("asset_id", "author_id", "week_start", "source", "metric", "value", "upload_id", "note")})
            session.add(row)
            existing[key] = row
    await session.flush()
    return len(entries)


async def _address_map(session: AsyncSession) -> dict[str, uuid.UUID | None]:
    """Normalised address to asset id; None when two assets share an address once tidied (neither may take the numbers)."""
    found: dict[str, uuid.UUID | None] = {}
    for asset_id, url in (await session.execute(select(AssetRecord.id, AssetRecord.url).where(AssetRecord.url.is_not(None)))).all():
        key = mp.normalise_url(url)
        if key:
            found[key] = None if key in found else asset_id
    return found


async def upload(session: AsyncSession, actor: Actor, *, data: bytes, file_name: str, source: str | None, week: date | None, preview: bool) -> MetricUploadResult:
    require_marketing(actor)
    if source and source not in ("search_console", "linkedin"):
        raise Unprocessable("Uploads are Search Console or LinkedIn files. Other numbers are typed in per asset.")
    if len(data) > MAX_BYTES:
        raise Unprocessable("That file is over 5 MB. Export a shorter period.")
    try:
        parsed = mp.parse(data, source, week)
    except (mp.ParseError, UnicodeDecodeError) as error:
        raise Unprocessable(str(error)) from error
    addresses = await _address_map(session)
    entries: list[dict[str, Any]] = []
    problems: list[dict[str, Any]] = list(parsed.bad)
    matched = 0
    for row in parsed.rows:
        key = mp.normalise_url(row.url)
        if key is None:
            problems.append({"line": row.lines[0], "url": row.url, "reason": "This is not a web address.", "kind": "bad"})
        elif key not in addresses:
            problems.append({"line": row.lines[0], "url": row.url, "reason": "No asset has this address. Add it to an asset and upload again.", "kind": "unmatched"})
        elif addresses[key] is None:
            problems.append({"line": row.lines[0], "url": row.url, "reason": "More than one asset has this address once tidied. Fix the assets first.", "kind": "unmatched"})
        else:
            matched += len(row.lines)
            entries += [{"asset_id": addresses[key], "author_id": None, "week_start": row.week, "source": parsed.source, "metric": m, "value": v} for m, v in row.values.items()]
    problems.sort(key=lambda p: p["line"])
    record = AssetMetricUpload(
        id=uuid.uuid4(), source=parsed.source, file_name=(file_name or "upload.csv")[:300], rows_total=parsed.rows_total, matched=matched, unmatched=problems, uploaded_by=actor.user_id
    )  # fmt: skip
    weeks = sorted({e["week_start"] for e in entries})
    if not preview:
        session.add(record)
        await session.flush()
        for e in entries:
            e["upload_id"] = record.id
        await upsert_many(session, entries, actor.user_id)
        await session.commit()
    return MetricUploadResult(
        id=None if preview else record.id, source=record.source, file_name=record.file_name, rows_total=record.rows_total, matched=matched,
        unmatched=[UnmatchedRow(**p) for p in problems], weeks=weeks, metrics_written=len(entries), preview=preview, created_at=None if preview else record.created_at,
    )  # fmt: skip


async def uploads(session: AsyncSession, actor: Actor, limit: int = 20) -> list[MetricUploadResult]:
    require_marketing(actor)
    rows = (await session.scalars(select(AssetMetricUpload).order_by(AssetMetricUpload.created_at.desc()).limit(limit))).all()
    return [
        MetricUploadResult(
            id=r.id, source=r.source, file_name=r.file_name, rows_total=r.rows_total, matched=r.matched, unmatched=[UnmatchedRow(**p) for p in r.unmatched or []],
            weeks=[], metrics_written=0, created_at=r.created_at,
        )  # fmt: skip
        for r in rows
    ]


async def write(session: AsyncSession, actor: Actor, asset_id: uuid.UUID, body: MetricWrite) -> MetricSeries:
    """Weekly numbers typed in for one asset, or credited to one author on it. Typing the same week again replaces it."""
    require_marketing(actor)
    await get(session, asset_id)
    week = mp.week_of(body.week_start)
    note = (body.note or "").strip() or None
    entries = [{"asset_id": asset_id, "author_id": body.author_id, "week_start": week, "source": _source(body.source), "metric": _clean_metric(m.metric), "value": m.value, "note": note} for m in body.metrics]
    await upsert_many(session, entries, actor.user_id)
    await session.commit()
    return await series(session, actor, asset_id, 12)


async def log_inbound(session: AsyncSession, actor: Actor, asset_id: uuid.UUID, body: InboundMessages) -> MetricSeries:
    """Quick log: messages a post brought in. Each log adds to the week's count and keeps its note."""
    require_marketing(actor)
    await get(session, asset_id)
    week = mp.week_of(body.week_start or datetime.now(UTC).date())
    row = await session.scalar(
        select(AssetMetric).where(AssetMetric.asset_id == asset_id, AssetMetric.author_id.is_(None), AssetMetric.week_start == week, AssetMetric.source == "manual", AssetMetric.metric == "inbound_messages")
    )
    note = (body.note or "").strip() or None
    if row:
        row.value += Decimal(body.count)
        row.note = "; ".join(part for part in (row.note, note) if part) or None
    else:
        session.add(AssetMetric(id=uuid.uuid4(), asset_id=asset_id, week_start=week, source="manual", metric="inbound_messages", value=Decimal(body.count), note=note, created_by_id=actor.user_id))
    await session.commit()
    return await series(session, actor, asset_id, 12)


def _since(weeks: int) -> date:
    return mp.week_of(datetime.now(UTC).date()) - timedelta(weeks=max(weeks, 1) - 1)


async def series(session: AsyncSession, actor: Actor, asset_id: uuid.UUID, weeks: int = 12) -> MetricSeries:
    require_marketing(actor)
    await get(session, asset_id)
    rows = (await session.scalars(select(AssetMetric).where(AssetMetric.asset_id == asset_id, AssetMetric.week_start >= _since(weeks)).order_by(AssetMetric.week_start, AssetMetric.source, AssetMetric.metric))).all()
    return MetricSeries(asset_id=asset_id, points=[MetricPoint.model_validate(r, from_attributes=True) for r in rows])


def _fold(rows: list[AssetMetric]) -> list[SummaryMetric]:
    """Counts add up over the weeks; rates and positions are averaged."""
    groups: dict[tuple[str, str], list[Decimal]] = defaultdict(list)
    for r in rows:
        groups[(r.source, r.metric)].append(r.value)
    return [SummaryMetric(source=s, metric=m, value=(sum(v) / len(v)) if m in AVERAGED else sum(v)) for (s, m), v in sorted(groups.items())]


async def summary(session: AsyncSession, actor: Actor, weeks: int = 8) -> MetricsSummary:
    """The last `weeks` weeks per asset (asset-level rows) and per author (rows credited to an author)."""
    require_marketing(actor)
    since = _since(weeks)
    rows = (await session.scalars(select(AssetMetric).where(AssetMetric.week_start >= since))).all()
    by_asset: dict[uuid.UUID, list[AssetMetric]] = defaultdict(list)
    by_author: dict[uuid.UUID, list[AssetMetric]] = defaultdict(list)
    for r in rows:
        if r.author_id:
            by_author[r.author_id].append(r)
        elif r.asset_id:
            by_asset[r.asset_id].append(r)
    titles = {a.id: a for a in (await session.scalars(select(AssetRecord).where(AssetRecord.id.in_(list(by_asset))))).all()} if by_asset else {}
    assets = [AssetSummary(asset_id=i, asset_key=titles[i].asset_key, title=titles[i].title, metrics=_fold(group)) for i, group in by_asset.items() if i in titles]
    assets.sort(key=lambda a: a.title.lower())
    authors = [AuthorSummary(author_id=i, metrics=_fold(group)) for i, group in by_author.items()]
    return MetricsSummary(weeks=[since + timedelta(weeks=n) for n in range(max(weeks, 1))], assets=assets, authors=authors)
