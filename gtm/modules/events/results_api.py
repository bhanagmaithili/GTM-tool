"""An event's Results: /events/{event_id}/results, /goals and /review/run. Anyone signed in (but a Finance account: gtm.platform.finance_access) can read; the people who edit events set goals. Sends nothing."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.events import accounts_service as service
from gtm.modules.events import results, results_goals, results_review, webinar_results
from gtm.modules.events.accounts_schemas import SlotRunStarted
from gtm.modules.events.results_schemas import EventResults, GoalsChange
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/{event_id}")


def _may_edit(actor: Actor) -> bool:
    return actor.can("manage_events") or actor.can("manage_sourcing")  # the same people as the event's own edits


async def _read(session: DbSession, event_id: uuid.UUID, actor: Actor) -> EventResults:
    event = await service.event_of(session, event_id)
    goals = await results_goals.read(session, event_id)
    actuals, groups, tier1, unmatched = await results.compute(session, event)
    return EventResults(
        event_id=event_id, can_edit_goals=_may_edit(actor), goals=goals, history=await results_goals.history(session, event_id),
        meetings=results.measure(goals.meetings, actuals.meetings), demos=results.measure(goals.demos, actuals.demos),
        pipeline=results.money_goal(goals.pipeline_amount, goals.pipeline_currency, actuals.deals.amounts), cost=results.money_goal(goals.cost_target, goals.cost_currency, actuals.spend.cost),
        actuals=actuals, groups=groups, tier1_available=tier1, unmatched=unmatched, webinar=await webinar_results.figures(session, event, actuals.spend.cost, [(m.id, m.company_id) for m in await results._meeting_rows(session, event_id)]), lessons=await results_review.lessons(session, event), counting_note=results.COUNTING_NOTE,
    )  # fmt: skip


@router.get("/results", response_model=EventResults)
async def event_results(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EventResults:
    """Goals beside what actually happened, worked out now from meetings, leads, deals and spend. Read only; money per currency, never converted."""
    return await _read(session, event_id, actor)


@router.put("/goals", response_model=EventResults)
async def set_event_goals(event_id: uuid.UUID, body: GoalsChange, session: DbSession, actor: CurrentActor) -> EventResults:
    """Set the event's goals to exactly what is sent (an empty field clears that goal). The edit is written to the goals' history."""
    if not _may_edit(actor):
        raise Forbidden("Setting event goals isn't part of your role.")
    await service.event_of(session, event_id)
    await results_goals.save(session, event_id, body, actor.user_id, utc_now_naive())
    await session.commit()
    return await _read(session, event_id, actor)


@router.post("/review/run", response_model=SlotRunStarted, status_code=status.HTTP_202_ACCEPTED)
async def show_last_editions_lessons(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SlotRunStarted:
    """Ask Studio what the earlier edition of this event teaches. Off (409) until the events.review slot is set up. The answer is only stored as a draft."""
    if not actor.can("manage_sourcing"):
        raise Forbidden("Starting a Studio run isn't part of your role.")
    run = await results_review.queue(session, await service.event_of(session, event_id), utc_now_naive(), started_by=actor.user_id)
    await session.commit()
    return SlotRunStarted(run_id=run.id)
