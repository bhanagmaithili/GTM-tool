"""event_review: the reviewed event's goals and actuals and its earlier edition. ``event_data`` {event, previous_edition: {id, name, date_start, date_end, edition_year} or None, goals {meetings_target, demos_target, pipeline_target, pipeline_currency, cost_target, cost_currency}, actuals}.
Numbers only (the same the Lessons review reads): no people and no leads. No event given: "No data yet". Read-only."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import accounts_fit as fit
from gtm.modules.events import results, results_goals, results_review
from gtm.modules.marketing_plan.audits_in_event_fit_score import event_of


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None) -> tuple[dict[str, Any], str | None]:
    row = await event_of(session, event)
    if row is None:
        return {}, "No data yet: no event given."
    goals = await results_goals.read(session, row.id)
    actuals, _groups, _tier, _unmatched = await results.compute(session, row)
    earlier = await results_review.previous_of(session, row)
    data = {
        "event": fit._event_view(row),
        "previous_edition": fit._event_view(earlier) if earlier else None,
        "goals": {"meetings_target": goals.meetings, "demos_target": goals.demos, "pipeline_target": str(goals.pipeline_amount) if goals.pipeline_amount is not None else None, "pipeline_currency": goals.pipeline_currency,
                  "cost_target": str(goals.cost_target) if goals.cost_target is not None else None, "cost_currency": goals.cost_currency},
        "actuals": actuals.model_dump(mode="json"),
    }  # fmt: skip
    return {"event_data": data}, None
