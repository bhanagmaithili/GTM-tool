"""What a person does with a gap: Add to Plan, Ignore, Reopen. A gap is a finding of the AI answers audit; its Plan slot is kept in the finding's own JSON (meta.slot_id, meta.slot_date). Nothing is sent or published; a slot is a to-plan row a person fills."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import schedule, slots
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.marketing_organic import common, reads_ai, refusals
from gtm.modules.marketing_organic.schemas import GapOut, SlotAdded
from gtm.modules.marketing_plan import findings
from gtm.modules.marketing_plan.audit_models import FindingRecord
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive


async def gap_of(session: AsyncSession, gap_id: uuid.UUID) -> FindingRecord:
    audit = await common.audit_of(session, reads_ai.KEY)
    row = await session.get(FindingRecord, gap_id)
    if row is None or audit is None or row.audit_id != audit.id:
        raise NotFound("That gap isn't there.")
    return row


async def gap_out(session: AsyncSession, row: FindingRecord) -> GapOut:
    who = {u.id: u.name for u in await session.scalars(select(UserRecord).where(UserRecord.id == row.closed_by_id))} if row.closed_by_id else {}
    return reads_ai._gap(row, who)  # noqa: SLF001 - the one shape the screen reads


async def _live_slot(session: AsyncSession, row: FindingRecord) -> tuple[uuid.UUID, date] | None:
    meta = row.meta or {}
    slot, when = common.person_id(meta.get("slot_id")), meta.get("slot_date")
    run = await session.get(Run, slot) if slot else None
    if run is None or run.slot_state is None:
        return None
    return slot, (date.fromisoformat(when) if isinstance(when, str) else (run.publish_on or date.today()))  # type: ignore[return-value]


async def add_to_plan(session: AsyncSession, row: FindingRecord) -> SlotAdded:
    channel = await common.channel_of(session, common.AI_TYPE)
    if channel is None or not channel.new_flow:
        raise Conflict(refusals.NOT_NEW_FLOW_GAP)
    if row.status == "dismissed":
        raise Conflict(refusals.NOT_ADDED_IGNORED)
    held = await _live_slot(session, row)
    if held is not None:
        raise Conflict(refusals.already_in_plan(held[1]))
    now = utc_now_naive()
    today = now.date()
    day = schedule.next_working(today + timedelta(days=14), await slots.holidays(session))
    try:
        item = await slots.add_one(session, channel.name, day, today, now, topic=row.title)
    except Unprocessable as why:
        raise Conflict(why.detail or "Not added: the channel's setup is not finished.") from None
    row.meta = {**(row.meta or {}), "slot_id": str(item.run_id), "slot_date": item.publish_on.isoformat() if item.publish_on else day.isoformat()}
    await session.commit()
    return SlotAdded(slot_id=item.run_id, slot_date=item.publish_on or day)


async def ignore(session: AsyncSession, row: FindingRecord, by: uuid.UUID) -> GapOut:
    held = await _live_slot(session, row)
    if held is not None and row.status != "dismissed":
        raise Conflict(refusals.not_ignored_in_plan(held[1]))
    await findings.dismiss(session, row, by)
    await session.commit()
    return await gap_out(session, row)


async def reopen(session: AsyncSession, row: FindingRecord) -> GapOut:
    if row.status == "dismissed":
        row.status, row.closed_at, row.closed_by_id, row.detail_hash = "open", None, None, None
        await session.commit()
    return await gap_out(session, row)
