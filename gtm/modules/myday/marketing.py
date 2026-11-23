"""GET /marketing/my-day: the Marketing My day list, one deduped row per item, in four groups, with the filter chips and (for leaders) the team's load.

Marketing people only; the Team tab is for the marketing head and admins (LEADER_ROLES). Sales My day, /tasks/queue and /events/my-deliverables are not touched.
The read model is in ``marketing_items`` and is re-exported here for the Control panel: ``my_items`` and ``team_load``.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from gtm.modules.content import pieces_view
from gtm.modules.content.service import require_marketing
from gtm.modules.events.checklist import TEAM_ZONE  # IST: what a person with no work time zone set sees (the team is in India); never bare UTC
from gtm.modules.me import work_zone
from gtm.modules.myday.marketing_decision import router as decision_router
from gtm.modules.myday.marketing_details import router as details_router
from gtm.modules.myday.marketing_items import done_items, my_items
from gtm.modules.myday.marketing_team import stale_approvals, team_load
from gtm.modules.myday.marketing_schemas import TAG_LABELS, MyDayAnswer, MyDayCounts, MyDayItem, Tab, Tag, TagCount
from gtm.platform import workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.clock import local_day
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.identity import LEADER_ROLES

__all__ = ["router", "my_items", "team_load"]
router = APIRouter(prefix="/marketing/my-day", tags=["marketing my day"])
router.include_router(decision_router)
router.include_router(details_router)


def _counts(items: list[MyDayItem], to_approve: int = 0) -> MyDayCounts:
    n = {g: sum(1 for i in items if i.group == g) for g in ("overdue", "today", "this_week", "later", "no_date")}
    return MyDayCounts(**n, to_approve=to_approve, open=n["overdue"] + n["today"] + n["this_week"] + n["no_date"])


def _tags(items: list[MyDayItem]) -> list[TagCount]:
    return [TagCount(tag=t, label=label, n=sum(1 for i in items if i.tag == t)) for t, label in TAG_LABELS.items() if any(i.tag == t for i in items)]


@router.get("", response_model=MyDayAnswer)
async def marketing_my_day(
    session: DbSession,
    actor: CurrentActor,
    tab: Tab = "my_day",
    tag: Annotated[Tag | None, Query(description="Show only this kind of item.")] = None,
    tz: Annotated[str | None, Query(max_length=64, description="Your time zone: 'today' and 'overdue' follow your clock. Left out: your work time zone, else IST (the team's zone), never UTC.")] = None,
) -> MyDayAnswer:
    """What is on the person's plate: overdue, today, this week and later, deduped. Counts equal the list; tags are counted before the filter."""
    require_marketing(actor)
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("This page is in the Marketing workspace.")
    if tab == "team" and actor.role not in LEADER_ROLES:
        raise Forbidden("The Team tab is for the marketing head and admins.")
    tz = tz or await work_zone.of_rep(session, actor.user_id) or TEAM_ZONE
    day = local_day(tz)
    everything = await my_items(session, actor.user_id, tz, day.now)
    if tab == "done":
        shown = await done_items(session, actor.user_id, tz)
    else:
        # My day: overdue, today, this week and the undated; Upcoming: later and the undated (the "No date" group is at the bottom of both)
        shown = [i for i in everything if i.group == "no_date" or (i.group == "later") == (tab == "upcoming")] if tab != "team" else []
    listed = [i for i in shown if tag is None or i.tag == tag]
    return MyDayAnswer(tab=tab, today=day.date, counts=_counts(everything, await pieces_view.to_approve_count(session, actor.user_id)), tags=_tags(shown), items=listed,
                       team=await team_load(session, day.now) if tab == "team" else None,
                       stale_approvals=await stale_approvals(session, day.now) if tab == "team" else None)
