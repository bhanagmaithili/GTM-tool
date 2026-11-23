"""What a person does with a site finding: Fix it (one task for the fix owner), Add to Plan (a Website fix piece), Ignore, Confirm fixed, It is still wrong. Nothing is sent or published; a task or a draft piece is made only when a person presses the button."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import site_fix
from gtm.modules.marketing_organic import common, reads_site, refusals
from gtm.modules.marketing_organic.schemas import FindingOut, PieceMade
from gtm.modules.marketing_plan import findings
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform.errors import Conflict, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive


async def finding_of(session: AsyncSession, finding_id: uuid.UUID) -> FindingRecord:
    row = await session.get(FindingRecord, finding_id)
    if row is None:
        raise NotFound("That finding isn't there.")
    audit = await session.get(AuditRecord, row.audit_id)
    if audit is None or audit.key not in reads_site.KEYS:
        raise NotFound("That finding isn't a site finding.")
    return row


async def out(session: AsyncSession, row: FindingRecord) -> FindingOut:
    channel = await common.channel_of(session, common.AUDIT_TYPE)
    floor = reads_site.RANK[reads_site.threshold_of(channel.setup if channel else {})]
    return reads_site._row(row, await reads_site._due(session, [row]), floor, await reads_site._pieces(session, [row]))  # noqa: SLF001 - the one shape the screen reads


async def _task_open(session: AsyncSession, task_id: uuid.UUID | None) -> bool:
    return task_id is not None and (await session.scalar(select(tasks.c.status).where(tasks.c.id == task_id))) == "open"


async def fix(session: AsyncSession, row: FindingRecord, by: uuid.UUID) -> FindingOut:
    """Fix it: ONE task for the fix owner (hand C's findings.ensure_task; with nobody to give it to it answers 409 in the mock's words)."""
    await findings.ensure_task(session, row, by)
    await session.commit()
    return await out(session, row)


async def add_to_plan(session: AsyncSession, row: FindingRecord, by: uuid.UUID) -> PieceMade:
    channel = await common.channel_of(session, common.AUDIT_TYPE)
    if channel is None or not channel.new_flow:
        raise Conflict(refusals.NOT_NEW_FLOW_FINDING)
    existing = await site_fix.any_piece(session, row.id)  # a posted Website fix counts: asking again must not make a second
    if existing is None and row.status != "open":
        raise Conflict("That finding is already closed, so there is nothing to fix.")
    piece = existing or await site_fix.create_from_finding(session, row.id, by)
    await session.commit()
    return PieceMade(piece_id=piece.id, piece_url=f"/marketing/pieces/{piece.id}", already=existing is not None, message=refusals.website_fix_already() if existing is not None else refusals.website_fix_made())


async def ignore(session: AsyncSession, row: FindingRecord, by: uuid.UUID) -> FindingOut:
    await findings.dismiss(session, row, by)
    await session.commit()
    return await out(session, row)


async def confirm_fixed(session: AsyncSession, row: FindingRecord) -> FindingOut:
    if row.status != "fixed":
        raise Conflict("Only a finding that a later audit no longer shows can be confirmed.")
    row.flagged = False
    await session.commit()
    return await out(session, row)


async def still_wrong(session: AsyncSession, row: FindingRecord) -> FindingOut:
    """The person says the fix did not work: the finding is open again and its task is reopened (not a new one); the row says so in plain words."""
    now = utc_now_naive()
    closed_on = (await session.scalar(select(tasks.c.completed_at).where(tasks.c.id == row.task_id))) if row.task_id else None
    who = None
    if row.task_id:
        owner = await session.scalar(select(tasks.c.assigned_to_id).where(tasks.c.id == row.task_id))
        who = await session.scalar(select(UserRecord.name).where(UserRecord.id == owner)) if owner else None
        await session.execute(tasks.update().where(tasks.c.id == row.task_id, tasks.c.status != "open").values(status="open", completed_at=None, updated_at=now))
    row.status, row.flagged, row.closed_at, row.closed_by_id = "open", False, None, None
    note = refusals.still_there(common.ist_day(now), common.ist_day(closed_on or row.closed_at or now), who or "the fix owner") if row.task_id else None
    row.meta = {**(row.meta or {}), "note": note} if note else row.meta
    await session.commit()
    return await out(session, row)
