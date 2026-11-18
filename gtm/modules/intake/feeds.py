"""Lead feeds: a sheet's rows become leads through ``service.receive`` (so every lead rule applies as it does for any sender).

The feed's column map says which sheet column is which lead field; a field left out is found by the aliases the LinkedIn CSV import uses, and any other
column is kept with the lead as ``form_answers``. A bad row is refused with its reason and never stops the rest. Nothing is sent to anyone.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake import service
from gtm.modules.intake.feed_schemas import Feed, FeedBody, FeedChange, FeedHealth, FeedList, KeyOption, Rejected, RowsResult
from gtm.modules.intake.linkedin_csv import _ALIASES
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import IntegrationKeyRecord, LeadFeedRecord, LeadFeedRowRecord
from gtm.modules.intake.schemas import LeadIn
from gtm.platform.errors import Conflict, NotFound, Unprocessable

STATUS_COLUMNS = {"crmstatus", "crmmessage"}
# lead field -> aliases; the LinkedIn CSV's, plus the fields the sheet script has always sent
ALIASES: dict[str, tuple[str, ...]] = {
    **{("external_id" if f == "id" else f): a for f, a in _ALIASES.items()},
    "form": ("form", "formname", "leadform"), "campaign": ("campaign", "campaignname"), "website": ("website", "domain", "companywebsite"), "message": ("message", "comments", "notes"),
    "lead_type": ("leadtype",), "channel": ("channel",), "asset": ("asset",), "utm_source": ("utmsource",), "utm_medium": ("utmmedium",), "utm_campaign": ("utmcampaign",),
    "utm_content": ("utmcontent",), "utm_term": ("utmterm",), "landing_page_url": ("landingpageurl", "landingpage", "pageurl"),
}  # fmt: skip
FIELDS = sorted(ALIASES)
LEAD_FIELDS = set(LeadIn.model_fields) - {"form", "channel", "lead_type", "external_id"}
_BY_ALIAS = {alias: field for field, aliases in ALIASES.items() for alias in aliases}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def map_row(row: dict, column_map: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """The lead's fields and the columns left over (kept as answers). A mapped column wins; otherwise a column is found by its name."""
    cells = {str(k).strip(): ("" if v is None else str(v).strip()) for k, v in row.items() if k and _norm(k) not in STATUS_COLUMNS}
    fields: dict[str, str] = {}
    used: set[str] = set()
    for field, column in column_map.items():
        if column in cells and field not in fields:
            used.add(column)
            if cells[column]:
                fields[field] = cells[column]
    for column, value in cells.items():
        field = _BY_ALIAS.get(_norm(column))
        if column in used or not field or field in column_map:
            continue
        used.add(column)
        if value and field not in fields:
            fields[field] = value
    return fields, {c: v[:500] for c, v in cells.items() if c not in used and v}


def row_id(feed: LeadFeedRecord, fields: dict[str, str]) -> str | None:
    given = fields.get("external_id", "") if feed.dedupe == "id_else_email_date" else ""
    email = fields.get("email", "").lower()
    basis = given or (f"{email}|{fields.get('date', '')}" if email else "")
    if not basis:
        return None
    return f"feed:{hashlib.sha1(f'{feed.id}|{basis}'.encode()).hexdigest()[:24]}"  # noqa: S324  a fingerprint, not a secret


async def load(session: AsyncSession, feed_id: uuid.UUID) -> LeadFeedRecord:
    feed = await session.get(LeadFeedRecord, feed_id)
    if feed is None:
        raise NotFound("That lead feed isn't there.")
    return feed


async def _log(session: AsyncSession, feed: LeadFeedRecord, outcome: str, reason: str | None, ref: str | None) -> None:
    session.add(LeadFeedRowRecord(id=uuid.uuid4(), feed_id=feed.id, outcome=outcome, reason=reason and reason[:500], row_ref=ref and ref[:200]))


async def receive_rows(session: AsyncSession, feed: LeadFeedRecord, key: IntegrationKeyRecord, rows: list[dict]) -> RowsResult:
    """Apply the map to each row and take it through the normal lead path; one outcome per row."""
    out = RowsResult(received=len(rows), sent=0, duplicates=0, tests=0, rejected=0, results=[])
    for index, row in enumerate(rows):
        fields, answers = map_row(row, feed.column_map)
        rid = row_id(feed, fields)
        ref = fields.get("external_id") or fields.get("email")
        outcome, reason = "rejected", None
        if rid is None:
            reason = "The row has no email and no id."
        elif await session.scalar(select(Lead.id).where(Lead.raw["sheet_row_id"].astext == rid).limit(1)):
            outcome = "duplicate"
        else:
            known = {k: v for k, v in fields.items() if k in LEAD_FIELDS}
            try:
                lead = LeadIn(**known, form=feed.form, channel=feed.channel, external_id=rid, sheet_row_id=rid, submitted_at=fields.get("date"), form_answers=answers or None,
                              **({"lead_type": fields["lead_type"]} if fields.get("lead_type") in {"demo_request", "contact_sales", "content_download", "event", "partnership", "other"} else {}))  # fmt: skip
                done = await service.receive(session, [lead], key=key, channel=feed.channel, commit=False)
                if done.errors:
                    reason = done.errors[0].message
                else:
                    outcome = "duplicate" if done.duplicates else "test" if done.tests else "sent"
            except Exception as error:  # a bad row never stops the rest
                reason = str(error).splitlines()[0][:300] if str(error) else "The row could not be read."
        await _log(session, feed, outcome, reason, ref)
        out.results.append(outcome)
        if outcome == "rejected":
            out.rejected += 1
            out.errors.append({"index": index, "message": reason})
        else:
            setattr(out, {"sent": "sent", "duplicate": "duplicates", "test": "tests"}[outcome], getattr(out, {"sent": "sent", "duplicate": "duplicates", "test": "tests"}[outcome]) + 1)
    await session.commit()
    return out


async def health(session: AsyncSession, feed_id: uuid.UUID, now: datetime | None = None) -> FeedHealth:
    now = now or datetime.now(UTC)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    R = LeadFeedRowRecord
    last = await session.scalar(select(func.max(R.at)).where(R.feed_id == feed_id))
    today = await session.scalar(select(func.count()).where(R.feed_id == feed_id, R.at >= start)) or 0
    week = (now - timedelta(days=7))
    seven = await session.scalar(select(func.count()).where(R.feed_id == feed_id, R.at >= week)) or 0
    bad = await session.scalar(select(func.count()).where(R.feed_id == feed_id, R.at >= week, R.outcome == "rejected")) or 0
    latest = (await session.scalars(select(R).where(R.feed_id == feed_id, R.outcome == "rejected").order_by(R.at.desc()).limit(20))).all()
    return FeedHealth(last_row_at=last, today=today, last_7_days=seven, rejected_7_days=bad, rejected=[Rejected(at=r.at, row_ref=r.row_ref, reason=r.reason) for r in latest])


async def _view(session: AsyncSession, feed: LeadFeedRecord) -> Feed:
    key = await session.get(IntegrationKeyRecord, feed.key_id)
    return Feed(id=feed.id, name=feed.name, channel=feed.channel, key_id=feed.key_id, key_name=key and key.name, key_prefix=key and key.prefix, key_revoked=bool(key and key.revoked_at),
                sheet_url=feed.sheet_url, column_map=feed.column_map or {}, form=feed.form, dedupe=feed.dedupe, retire_note=feed.retire_note, enabled=feed.enabled, health=await health(session, feed.id))  # fmt: skip


async def listing(session: AsyncSession) -> FeedList:
    feeds = (await session.scalars(select(LeadFeedRecord).order_by(LeadFeedRecord.created_at))).all()
    keys = (await session.scalars(select(IntegrationKeyRecord).order_by(IntegrationKeyRecord.created_at.desc()))).all()
    return FeedList(feeds=[await _view(session, f) for f in feeds], keys=[KeyOption(id=k.id, name=k.name, prefix=k.prefix, revoked=k.revoked_at is not None) for k in keys], fields=FIELDS)


def _check_map(column_map: dict[str, str]) -> dict[str, str]:
    unknown = sorted(set(column_map) - set(FIELDS))
    if unknown:
        raise Unprocessable(f"Not a lead field: {', '.join(unknown)}.")
    return {f: c.strip() for f, c in column_map.items() if c and c.strip()}


async def _key(session: AsyncSession, key_id: uuid.UUID) -> IntegrationKeyRecord:
    key = await session.get(IntegrationKeyRecord, key_id)
    if key is None:
        raise Unprocessable("That integration key isn't there.")
    return key


async def create(session: AsyncSession, user_id: uuid.UUID | None, body: FeedBody) -> Feed:
    await _key(session, body.key_id)
    if await session.scalar(select(LeadFeedRecord.id).where(func.lower(LeadFeedRecord.name) == body.name.strip().lower())):
        raise Conflict("A lead feed with that name already exists.")
    feed = LeadFeedRecord(id=uuid.uuid4(), name=body.name.strip(), channel=body.channel.strip(), key_id=body.key_id, sheet_url=body.sheet_url, column_map=_check_map(body.column_map),
                          form=" ".join(body.form.split()), dedupe=body.dedupe, retire_note=body.retire_note, created_by_id=user_id)  # fmt: skip
    session.add(feed)
    await session.commit()
    return await _view(session, feed)


async def change(session: AsyncSession, feed_id: uuid.UUID, body: FeedChange) -> Feed:
    feed = await load(session, feed_id)
    data = body.model_dump(exclude_unset=True)
    if "key_id" in data and data["key_id"] and data["key_id"] != feed.key_id:
        await _key(session, data["key_id"])
        feed.key_id = data["key_id"]
        feed.key_paused = False
    if data.get("name") and data["name"].strip().lower() != feed.name.lower() and await session.scalar(select(LeadFeedRecord.id).where(func.lower(LeadFeedRecord.name) == data["name"].strip().lower())):
        raise Conflict("A lead feed with that name already exists.")
    for field in ("name", "channel", "sheet_url", "form", "dedupe", "retire_note"):
        if field in data and (data[field] is not None or field in ("sheet_url", "retire_note")):
            setattr(feed, field, data[field].strip() if isinstance(data[field], str) else data[field])
    if data.get("column_map") is not None:
        feed.column_map = _check_map(data["column_map"])
    if data.get("enabled") is not None and data["enabled"] != feed.enabled:
        key = await session.get(IntegrationKeyRecord, feed.key_id)
        if data["enabled"]:
            if key is not None and feed.key_paused:
                key.revoked_at = None  # only a key the feed itself turned off comes back; one an admin revoked by hand stays revoked
            feed.key_paused = False
        elif key is not None and key.revoked_at is None:
            key.revoked_at = datetime.now(UTC)
            feed.key_paused = True
        feed.enabled = data["enabled"]
    feed.updated_at = datetime.now(UTC)
    await session.commit()
    return await _view(session, feed)


async def remove(session: AsyncSession, feed_id: uuid.UUID) -> None:
    feed = await load(session, feed_id)
    await session.delete(feed)
    await session.commit()
