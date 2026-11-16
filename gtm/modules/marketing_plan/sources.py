"""Lead sources (CP1c): add, change, map to the lead fields, remove. Every write leaves a trail row and a Review log line."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import trail
from gtm.modules.marketing_plan.models import MotionRecord, SourceRecord
from gtm.modules.marketing_plan.vocabulary import KEY_FIELDS, REACHES
from gtm.platform.errors import NotFound, Unprocessable

LOWER = frozenset({"utm_source", "utm_medium", "utm_campaign"})


Rule = list[tuple[str, tuple[str, ...]]]
FIXED_VALUES = {"lead_type": ("demo_request", "contact_sales", "content_download", "event", "partnership", "other")}  # fields whose values are a fixed list: a wrong value cannot save
HELP = ("Map a source as field=value, with the field one of: " + ", ".join(KEY_FIELDS) + ". Use | for any of several values (utm_medium=paid|social) and ; to need several conditions "
        "(utm_source=linkedin|reddit;utm_medium=paid|social). A value ending in * matches by its start (channel=events:*).")


def parse_key(key: str | None, strict: bool = True) -> Rule | None:
    """'utm_source=linkedin|reddit;utm_medium=paid' is [(utm_source, (linkedin, reddit)), (utm_medium, (paid,))]: | is any of, ; is all of. Blank is no mapping.
    UTM source, medium and campaign are matched in lower case, as they are stored; a field with a fixed list of values (lead_type) takes only those."""
    key = (key or "").strip()
    if not key:
        return None
    rule: Rule = []
    for part in key.split(";"):
        field, sep, value = part.partition("=")
        field = field.strip().lower()
        values = tuple(dict.fromkeys(v.strip().lower() if field in LOWER else v.strip() for v in value.split("|") if v.strip()))
        if not sep or not values or field not in KEY_FIELDS:
            raise Unprocessable(HELP)
        if strict and any(field == f for f, _ in rule):
            raise Unprocessable(f"{field} appears twice: put its values together with |.")
        if strict and field == "landing_page_url" and any(not v.startswith("/") for v in values):
            raise Unprocessable("Give the page path, starting with / (for example /case-study/*): the address is matched by its path, not its host.")
        if strict and field in FIXED_VALUES and (bad := [v for v in values if v not in FIXED_VALUES[field]]):
            raise Unprocessable(f"{bad[0]} is not a {field}. Pick one of: {', '.join(FIXED_VALUES[field])}.")
        rule.append((field, values))
    return rule


def read_key(key: str | None) -> Rule | None:
    """A stored rule as the read paths use it: lenient about rules saved before the stricter checks (they simply match nothing), and a rule that cannot be read at all is no mapping, never an error."""
    try:
        return parse_key(key, strict=False)
    except Unprocessable:
        return None


def format_rule(rule: Rule) -> str:
    return ";".join(f"{field}={'|'.join(values)}" for field, values in rule)


def _clean(fields: dict[str, Any]) -> dict[str, Any]:
    out = {k: (v.strip() or None) if isinstance(v, str) else v for k, v in fields.items()}
    if "source" in out and out["source"] is None:
        raise Unprocessable("A lead source needs a name.")
    if out.get("reaches_crm") is not None and out["reaches_crm"] not in REACHES:
        raise Unprocessable("Reaches the CRM is Yes, Partly or No.")
    if "attribution_key" in out:
        parsed = parse_key(out["attribution_key"])
        out["attribution_key"] = format_rule(parsed) if parsed else None
    return out


async def one(session: AsyncSession, source_id: uuid.UUID) -> tuple[MotionRecord, SourceRecord]:
    row = await session.get(SourceRecord, source_id)
    if row is None:
        raise NotFound("That lead source isn't in the plan.")
    return await session.get(MotionRecord, row.motion_id), row


async def add(session: AsyncSession, motion: MotionRecord, actor_id: uuid.UUID, fields: dict[str, Any]) -> SourceRecord:
    fields = _clean(fields)
    if await session.scalar(select(SourceRecord.id).where(SourceRecord.motion_id == motion.id, SourceRecord.source == fields["source"])) is not None:
        raise Unprocessable("This motion already has a lead source with that name.")
    top = await session.scalar(select(SourceRecord.sort_order).where(SourceRecord.motion_id == motion.id).order_by(SourceRecord.sort_order.desc()).limit(1))
    row = SourceRecord(motion_id=motion.id, sort_order=(top or 0) + 1, **fields)
    session.add(row)
    await session.flush()
    trail.created(session, by=actor_id, motion_id=motion.id, kind="source", record_id=row.id, name=row.source)
    trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Added the lead source {row.source} to {motion.name}.")
    return row


async def change(session: AsyncSession, motion: MotionRecord, row: SourceRecord, actor_id: uuid.UUID, sent: dict[str, Any]) -> None:
    sent = _clean(sent)
    if sent.get("source") and sent["source"] != row.source and await session.scalar(
        select(SourceRecord.id).where(SourceRecord.motion_id == motion.id, SourceRecord.source == sent["source"])) is not None:
        raise Unprocessable("This motion already has a lead source with that name.")
    diffs = {field: (getattr(row, field), value) for field, value in sent.items()}
    for field, value in sent.items():
        setattr(row, field, value)
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="source", record_id=row.id, action="edit", diffs=diffs)
    if "attribution_key" in sent and diffs["attribution_key"][0] != sent["attribution_key"]:
        trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Lead source {row.source}: " + (f"counted by {sent['attribution_key']}." if sent["attribution_key"] else "no longer counted."))


async def remove(session: AsyncSession, motion: MotionRecord, row: SourceRecord, actor_id: uuid.UUID) -> None:
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="source", record_id=row.id, action="delete", diffs={"name": (row.source, None)})
    trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Removed the lead source {row.source} from {motion.name}.")
    await session.delete(row)
