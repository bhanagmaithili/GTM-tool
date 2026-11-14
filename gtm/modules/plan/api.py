"""The sales plan: its numbers (admins and the Head of Sales), everyone's scorecard, and the AE's call on first meetings.

Anyone sees their own scorecard. The team view and other people's scorecards are for admins and whoever can manage
the team. Marking a first meeting is for its AE, admins and the Head of Sales.
"""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Query

from gtm.modules.plan import activity_rows, attainment, credit, partner_plan, qualify, quotas, roi, rules, service, weekly
from gtm.modules.plan.schemas import (Attainment, DealCredit, FirstMeeting, FirstMeetingDetail, Period, PlanPersonUpdate, PlanQuotaIn, PlanUpdate, PlanView,
                                      QualificationIn, RoiReviewIn, Scorecard, TeamPlan)  # fmt: skip
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/plan", tags=["plan"])
router.include_router(activity_rows.router)


async def _view(session: DbSession, can_edit: bool) -> PlanView:
    ctx, _ = await service.context(session)
    version, settings = await rules.in_force(session, ctx.today)
    history = await rules.versions(session)
    current = next((v for v in history if version and v.id == version.id), None)
    return PlanView(settings=settings, quotas=await quotas.listing(session), version=current, versions=history, people=await rules.people(session), can_edit=can_edit)


@router.get("/partners", response_model=partner_plan.PartnerPlan)
async def get_partner_plan(session: DbSession, actor: CurrentActor) -> partner_plan.PartnerPlan:
    """The Partnerships team target and how far the team is (spec 46.9). For anyone working in Partnerships."""
    if not actor.can("partner_workspace"):
        raise Forbidden("Partnerships isn't part of your role.")
    return await partner_plan.partner_plan(session, utc_now_naive().date())


@router.get("/settings", response_model=PlanView)
async def get_plan(session: DbSession, actor: CurrentActor) -> PlanView:
    return await _view(session, rules.can_edit(actor) and not actor.impersonated_by)


@router.put("/settings", response_model=PlanView)
async def update_plan(body: PlanUpdate, session: DbSession, actor: CurrentActor) -> PlanView:
    await rules.save(session, actor, body.settings, body.effective_from, body.note)
    return await _view(session, True)


@router.put("/quotas", response_model=PlanView)
async def update_quota(body: PlanQuotaIn, session: DbSession, actor: CurrentActor) -> PlanView:
    """Set or clear one quota: an AE's for a quarter or an SDR's for a month, for the whole role or one person (their own row wins and covers ramp)."""
    rules.require_edit(actor)
    await quotas.save(session, actor, body)
    return await _view(session, True)


@router.put("/people", response_model=PlanView)
async def update_people(body: list[PlanPersonUpdate], session: DbSession, actor: CurrentActor) -> PlanView:
    await rules.save_people(session, actor, body)
    return await _view(session, True)


@router.get("/week/me", response_model=weekly.WeeklyLine | None)
async def my_week(session: DbSession, actor: CurrentActor, on: date | None = Query(None, description="A day in the week to show.")) -> weekly.WeeklyLine | None:
    """Your qualified first meetings this week against the plan's weekly target (monthly over four, rounded up). Empty when the plan doesn't measure you."""
    return await weekly.weekly_line(session, actor.user_id, on)


@router.get("/week/team", response_model=weekly.WeeklyTeam)
async def team_week(session: DbSession, actor: CurrentActor, on: date | None = Query(None)) -> weekly.WeeklyTeam:
    """Everyone the plan measures this week, by pod, with pod totals. For admins and whoever sees the team's scorecards."""
    if not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see the team's scorecards.")
    return await weekly.weekly_team(session, on)


@router.get("/me", response_model=Scorecard)
async def my_scorecard(session: DbSession, actor: CurrentActor, on: date | None = Query(None, description="A day in the period to show."),
                       period: Period | None = Query(None, description="Month or quarter; an AE opens on the quarter, an SDR on the month.")) -> Scorecard:  # fmt: skip
    return await service.for_person(session, actor.user_id, on, period or await service.default_period(session, actor.user_id))


@router.get("/people/{user_id}", response_model=Scorecard)
async def person_scorecard(user_id: uuid.UUID, session: DbSession, actor: CurrentActor, on: date | None = Query(None), period: Period | None = Query(None)) -> Scorecard:
    if user_id != actor.user_id and not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see other people's scorecards.")
    return await service.for_person(session, user_id, on, period or await service.default_period(session, user_id))


@router.get("/team", response_model=TeamPlan)
async def team_plan(session: DbSession, actor: CurrentActor, on: date | None = Query(None), period: Period = Query("month")) -> TeamPlan:
    if not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see the team plan.")
    return await service.team(session, on, period)


@router.get("/attainment", response_model=Attainment)
async def get_attainment(
    session: DbSession, actor: CurrentActor,
    offset: int = Query(0, ge=-8, le=4, description="Quarters from this one: -1 is last quarter, 1 is next."),
    reps: list[uuid.UUID] | None = Query(None, description="Only these AEs."),
) -> Attainment:  # fmt: skip
    """Quota attainment and pipeline coverage for a fiscal quarter. Admins and the Head of Sales see every AE; anyone else, their own."""
    only = set(reps) if reps else None
    if not actor.can("view_team_scorecards"):
        only = {actor.user_id}
    return await attainment.report(session, offset, only)


@router.get("/meetings/{meeting_id}", response_model=FirstMeetingDetail)
async def first_meeting(meeting_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FirstMeetingDetail:
    ctx, since = await service.context(session)
    return await qualify.detail(session, actor, ctx, meeting_id, since)


@router.put("/meetings/{meeting_id}", response_model=FirstMeeting)
async def mark_first_meeting(meeting_id: uuid.UUID, body: QualificationIn, session: DbSession, actor: CurrentActor) -> FirstMeeting:
    ctx, since = await service.context(session)
    return await qualify.decide(session, actor, ctx, meeting_id, body, since)


@router.put("/meetings/{meeting_id}/roi-review", response_model=RoiReviewIn)
async def mark_roi_review(meeting_id: uuid.UUID, body: RoiReviewIn, session: DbSession, actor: CurrentActor) -> RoiReviewIn:
    """Mark a held client meeting as an ROI review (or take it back): the meeting's AE, admins and the Head of Sales."""
    return await roi.mark(session, actor, meeting_id, body.roi_review)


@router.put("/deals/{deal_id}/credit", response_model=DealCredit)
async def set_deal_credit(deal_id: uuid.UUID, body: DealCredit, session: DbSession, actor: CurrentActor) -> DealCredit:
    """First-year ACV: the deal's AE, admins and the Head of Sales. Founder credit: admins and the Head of Sales, who agree it with the CEO."""
    return await credit.save(session, actor, deal_id, body)
