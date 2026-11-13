"""A reviewer's comment, turned into a re-research (spec 5.4 and 29.3). Each is one call to the re-research agent, whose answer comes back as a result."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import String, cast, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.sourcing import ingest, past_context
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import ReviewCommentRecord, SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES, RETURNS_TO

SLOT = "sourcing.rework"
# A partner row is re-researched by Partnerships' own agent (spec 46.12) and by no other: until it is on, the row waits.
PARTNER_SLOT = "partner.rework"
SLOTS = (SLOT, PARTNER_SLOT)
MODE = "REWORK"
_a = SourcingAccountRecord
_c = ReviewCommentRecord
_BATCH = 20


def _back_to(row: SourcingAccountRecord, otherwise: str) -> str:
    """Research asked for on a row waiting for a different decision goes back to waiting for it."""
    return next((note[RETURNS_TO] for note in reversed(row.routing_notes or []) if isinstance(note, dict) and note.get(RETURNS_TO)), otherwise)


def apply_resubmission(row: SourcingAccountRecord, research: dict[str, Any], changes: list[Any], key: str, now: datetime, rates: dict[str, float]) -> bool:
    """Keep the old version, take the new one. The same key twice changes nothing, however it arrived."""
    if row.last_resubmit_key == key or row.status != "rework_requested":
        return False
    back = _back_to(row, "resubmitted")
    row.research_history = [*(row.research_history or []), {"research": row.research, "run_id": row.run_id, "round": row.review_round, "at": now.isoformat()}]
    ingest.apply_research(row, {**(row.research or {}), **research, "changes": changes}, row.run_id, rates)
    row.status, row.last_resubmit_key, row.review_round, row.review_loop_state, row.review_loop_error, row.resubmitted_at, row.updated_at = back, key, row.review_round + 1, "none", None, now, now
    return True


async def plan(session: AsyncSession, now: datetime) -> int:
    """Every account waiting on a re-research gets one, once its comments have words. It waits if its agent isn't set up yet: a partner row
    needs the partner re-work agent, never the shared one."""
    shared, partner = await session.get(StudioJobSlotRecord, SLOT), await session.get(StudioJobSlotRecord, PARTNER_SLOT)
    shared = shared if shared is not None and shared.ready else None
    partner = partner if partner is not None and partner.ready else None  # Never the shared slot: a partner row waits for its own (12 Nov).
    if shared is None and partner is None:
        await session.commit()
        return 0
    transcribing = exists().where(_c.sourcing_account_id == _a.id, _c.transcript_status == "pending", _c.purpose == "comment")
    going = exists().where(StudioRunRecord.job_slot.in_(SLOTS), StudioRunRecord.status.in_(ACTIVE_RUN_STATES), StudioRunRecord.request["sourcing_account_id"].astext == cast(_a.id, String))
    rows = (await session.scalars(select(_a).where(_a.status == "rework_requested", _a.is_test.is_(False), ~transcribing, ~going).order_by(_a.updated_at).limit(_BATCH))).all()
    queued = 0
    for row in rows:
        slot = partner if row.section == "partner" else shared
        if slot is None:
            continue
        session.add(StudioRunRecord(id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section=row.section, is_test=False, queued_at=now, counts={}, skipped=[], request={"mode": MODE, "sourcing_account_id": str(row.id)}))
        queued += 1
    await session.commit()
    return queued


async def build(session: AsyncSession, run: StudioRunRecord) -> dict[str, Any]:
    row = await session.get(_a, uuid.UUID(str((run.request or {}).get("sourcing_account_id"))))
    if row is None:
        raise StudioError("That account has gone since this was queued.")
    comments = (await session.scalars(select(_c.text).where(_c.sourcing_account_id == row.id, _c.purpose == "comment", _c.round == row.review_round, _c.text.is_not(None)).order_by(_c.created_at))).all()
    return {"mode": MODE, "domain": row.domain, "company": row.company_name, "motion": row.motion, "round": row.review_round, "research": row.research, "past_context": await past_context.of_row(session, row), "comments": list(comments)}


async def note_failure(session: AsyncSession, run: StudioRunRecord, error: str | None, now: datetime) -> None:
    """Nothing more is coming: hand it back to the reviewer, who can still approve or ignore it."""
    row = await session.get(_a, uuid.UUID(str((run.request or {}).get("sourcing_account_id"))), with_for_update=True)
    if row is not None and row.status == "rework_requested":
        row.status, row.review_loop_state, row.review_loop_error, row.updated_at = _back_to(row, "pending_review"), "failed", error or "The re-research didn't finish.", now


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    run.status, run.ended_at, run.error = status, now, error
    row = await session.get(_a, uuid.UUID(str((run.request or {}).get("sourcing_account_id"))), with_for_update=True, populate_existing=True)
    if row is None:
        return
    if status == "succeeded" and output:
        research = output["research"] if isinstance(output.get("research"), dict) else output
        changes = output.get("changes") or research.get("changes") or []
        rates = sourcing_settings.rates_of(await sourcing_settings.load(session))
        if apply_resubmission(row, research, changes if isinstance(changes, list) else [changes], str(run.id), now, rates):
            run.ingested_at = now
            return
    await note_failure(session, run, error, now)


async def partner_waiting(session: AsyncSession) -> str | None:
    """What Partnerships' sourcing is waiting on: its own research and re-work workflows (they never borrow Sales'). None when both are set up."""
    notes = []
    if not (await sourcing_settings.slot_for_motion(session, "M3")).ready:
        notes.append("Waiting for the Partnerships research workflow to be set up.")
    rework_slot = await session.get(StudioJobSlotRecord, PARTNER_SLOT)
    if rework_slot is None or not rework_slot.ready:
        waiting = await session.scalar(select(func.count()).select_from(SourcingAccountRecord).where(SourcingAccountRecord.section == "partner", SourcingAccountRecord.status == "rework_requested", SourcingAccountRecord.is_test.is_(False)))
        if waiting:
            notes.append(f"{waiting} {'account is' if waiting == 1 else 'accounts are'} waiting for the Partnerships re-work workflow to be set up.")
    return " ".join(notes) or None
