"""The ``events.review`` Studio job (an agent, seeded OFF): what the earlier edition of an event teaches the next one.

The CRM sends the earlier edition's goals and what actually happened (the same figures the Results tab shows), Studio answers, and the CRM stores the answer as a draft
review on the event whose page asked. Nothing is sent, no status or lead changes, and the agent's own numbers show beside the CRM's. The slot ships OFF with no agent ID.

Payload (flat ``event_id`` = the REVIEWED, earlier edition; ``data`` is a JSON string): ``{event_id, for_event_id, event{...}, previous_of{...}, goals{...}, actuals{...}, funnel{captured, touched_in_2_days, demo_scheduled, cold, no_show, untouched}, logistics_cost{travel, booth, goodies, shipping: {currency: cents}}, by_group[...], unmatched_scans, leads[...], truncated_by_crm, notes[]}``.
Answer: ``{summary, vs_goal, what_worked[], what_didnt[], recommendation: repeat|drop|change, reasons[], next_year_notes}``.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.events import accounts_fit as fit
from gtm.modules.events import results, results_goals, results_review_data
from gtm.modules.events.during_models import EventLeadDetailRecord as D
from gtm.modules.events.models import EventRecord
from gtm.modules.events.results_models import EventReviewRecord
from gtm.modules.events.results_schemas import Lessons, PreviousEdition, ReviewedActuals
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from gtm.platform.errors import Unprocessable

SLOT = "events.review"
MAX_LEADS = 200
NONE_EARLIER = "There is no earlier edition of this event in the CRM to look back on (the same name, with an earlier date)."


def _event_id(run: StudioRunRecord) -> uuid.UUID:
    return uuid.UUID(str((run.request or {}).get("event_id")))


async def previous_of(session: AsyncSession, event: EventRecord) -> EventRecord | None:
    """The same event's last edition: same name (any case), an earlier start date, the latest of those."""
    if event.date_start is None:
        return None
    return await session.scalar(select(EventRecord).where(func.lower(EventRecord.name) == event.name.lower(), EventRecord.id != event.id, EventRecord.date_start < event.date_start).order_by(EventRecord.date_start.desc()).limit(1))


def _own(run: StudioRunRecord) -> bool:
    """A post-event review (E49-1) reviews the event itself, not its earlier edition."""
    return bool((run.request or {}).get("self_review"))


async def queue_own(session: AsyncSession, event: EventRecord, now: datetime) -> StudioRunRecord:
    """Ask for the review of this event itself, as the scheduled post-event review does. 409 while the slot is off. The caller commits."""
    return await fit.queue(session, event, SLOT, now, started_by=None, extra={"self_review": True})


async def queue(session: AsyncSession, event: EventRecord, now: datetime, *, started_by: uuid.UUID | None) -> StudioRunRecord:
    """Ask for the review. 409 while the slot is off; 422 when there is no earlier edition. The caller commits."""
    if await previous_of(session, event) is None:
        raise Unprocessable(NONE_EARLIER)
    return await fit.queue(session, event, SLOT, now, started_by=started_by)


def _brief(event: EventRecord) -> dict[str, Any]:
    return {"id": str(event.id), "name": event.name, "type": event.type, "date_start": event.date_start.isoformat() if event.date_start else None, "date_end": event.date_end.isoformat() if event.date_end else None, "location": event.location, "city": event.city, "edition_year": event.edition_year}


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    current = await session.get(EventRecord, _event_id(run))
    if current is None:
        raise StudioError("That event was deleted before its review started.")
    earlier = current if _own(run) else await previous_of(session, current)
    if earlier is None:
        raise StudioError(NONE_EARLIER)
    goals = await results_goals.read(session, earlier.id)
    actuals, groups, _tier, unmatched = await results.compute(session, earlier)
    rows = (await session.execute(select(D.lead_id, Lead.account_id, D.rating, D.outcome, D.end_status, D.captured_at, D.deal_id).join(Lead, Lead.id == D.lead_id).where(D.event_id == earlier.id))).all()
    order = {"hot": 0, "warm": 1, "cold": 2}
    ranked = sorted(rows, key=lambda r: order.get(r.rating or "", 3))
    sent = [{"lead_id": str(r.lead_id), "company_id": str(r.account_id) if r.account_id else None, "rating": r.rating, "outcome": r.outcome, "end_status": r.end_status, "deal_id": str(r.deal_id) if r.deal_id else None} for r in ranked[:MAX_LEADS]]
    data = {
        "event": _brief(earlier), "previous_of": None if _own(run) else _brief(current), "post_event": _own(run),
        "goals": {"meetings_target": goals.meetings, "demos_target": goals.demos, "pipeline_target": str(goals.pipeline_amount) if goals.pipeline_amount is not None else None, "pipeline_currency": goals.pipeline_currency,
                  "cost_target": str(goals.cost_target) if goals.cost_target is not None else None, "cost_currency": goals.cost_currency},
        "actuals": actuals.model_dump(mode="json"), "by_group": [g.model_dump(mode="json") for g in groups], "unmatched_scans": unmatched.count, "funnel": await results_review_data.funnel(session, ranked), "logistics_cost": await results_review_data.logistics_cost(session, earlier), "leads": sent, "truncated_by_crm": len(rows) > MAX_LEADS,
        "notes": ["Amounts are in the stated currency; mixed currencies are listed per currency and never converted. logistics_cost is in cents per currency."],
    }  # fmt: skip
    return {"data": json.dumps(data), "event_id": str(earlier.id)}


def _texts(value: Any) -> list[str]:
    return [str(x)[:600] for x in value if isinstance(x, str | int | float)] if isinstance(value, list) else []


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """Keep the answer as a draft review on the event, once. Nothing else changes."""
    if output and run.ingested_at is None and _own(run):
        from gtm.modules.events import post_review

        await post_review.keep_draft(session, _event_id(run), run, output, now)  # a post-event review is kept apart from the next edition's "last edition's lessons"
        run.ingested_at = now
        run.counts = {**(run.counts or {}), "reviewed": 1, "partial": partial}
    elif output and run.ingested_at is None:
        event_id = _event_id(run)
        current = await session.get(EventRecord, event_id)
        if current is not None:
            ws = workspace.current(session)
            row = await session.scalar(select(EventReviewRecord).where(EventReviewRecord.event_id == event_id, EventReviewRecord.workspace == ws))
            if row is None:
                row = EventReviewRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws)
                session.add(row)
            earlier = current if _own(run) else await previous_of(session, current)
            say = output.get("recommendation")
            row.reviewed_event_id = earlier.id if earlier else None
            row.summary = str(output.get("summary") or "")[:4000] or None
            row.vs_goal = output.get("vs_goal") if isinstance(output.get("vs_goal"), dict) else {}
            row.what_worked, row.what_didnt, row.reasons = _texts(output.get("what_worked")), _texts(output.get("what_didnt")), _texts(output.get("reasons"))
            row.recommendation = say if say in ("repeat", "drop", "change") else None
            row.next_year_notes = str(output.get("next_year_notes") or "")[:4000] or None
            row.run_id, row.created_at = run.id, now
        run.ingested_at = now
        run.counts = {**(run.counts or {}), "reviewed": 1, "partial": partial}
        run.health = output.get("health") if isinstance(output.get("health"), dict) else run.health
    run.status, run.ended_at, run.error = status, now, error


async def lessons(session: AsyncSession, event: EventRecord) -> Lessons:
    earlier = await previous_of(session, event)
    previous = PreviousEdition(id=earlier.id, name=earlier.name, date_start=earlier.date_start) if earlier else None
    last = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == SLOT, StudioRunRecord.request["event_id"].astext == str(event.id)).order_by(StudioRunRecord.queued_at.desc()).limit(1))).first()
    state = "none" if last is None else last.status
    row = await session.scalar(select(EventReviewRecord).where(EventReviewRecord.event_id == event.id, EventReviewRecord.workspace == workspace.current(session)))
    out = Lessons(previous=previous, status=state, error=last.error if last and last.status == "failed" else None, asked_at=last.queued_at if last else None)
    if row is not None:
        mine = None
        if earlier is not None:
            actuals, _groups, _tier, _unmatched = await results.compute(session, earlier)
            mine = ReviewedActuals(meetings=actuals.meetings, demos=actuals.demos, leads=actuals.leads.total, deals=actuals.deals.count, pipeline=actuals.deals.amounts, cost=actuals.spend.cost)
        out = out.model_copy(update={"crm_actuals": mine, "summary": row.summary, "recommendation": row.recommendation, "vs_goal": row.vs_goal or {}, "what_worked": row.what_worked or [], "what_didnt": row.what_didnt or [], "reasons": row.reasons or [], "next_year_notes": row.next_year_notes})
    return out
