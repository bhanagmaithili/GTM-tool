"""The sales plan: its numbers (admins and the Head of Sales), everyone's scorecard, and the AE's call on first meetings.

Anyone sees their own scorecard. The team view and other people's scorecards are for admins and whoever can manage
the team. Marking a first meeting is for its AE, admins and the Head of Sales.
"""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Query

from gtm.modules.plan import attainment, credit, partner_plan, qualify, rules, service
from gtm.modules.plan.schemas import Attainment, DealCredit, FirstMeeting, FirstMeetingDetail, PlanPersonUpdate, PlanUpdate, PlanView, QualificationIn, Scorecard, TeamPlan
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/plan", tags=["plan"])


async def _view(session: DbSession, can_edit: bool) -> PlanView:
    ctx, _ = await service.context(session)
    version, settings = await rules.in_force(session, ctx.today)
    history = await rules.versions(session)
    current = next((v for v in history if version and v.id == version.id), None)
    return PlanView(settings=settings, version=current, versions=history, people=await rules.people(session), can_edit=can_edit)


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


@router.put("/people", response_model=PlanView)
async def update_people(body: list[PlanPersonUpdate], session: DbSession, actor: CurrentActor) -> PlanView:
    await rules.save_people(session, actor, body)
    return await _view(session, True)


@router.get("/me", response_model=Scorecard)
async def my_scorecard(session: DbSession, actor: CurrentActor, on: date | None = Query(None, description="A day in the month to show.")) -> Scorecard:
    return await service.for_person(session, actor.user_id, on)


@router.get("/people/{user_id}", response_model=Scorecard)
async def person_scorecard(user_id: uuid.UUID, session: DbSession, actor: CurrentActor, on: date | None = Query(None)) -> Scorecard:
    if user_id != actor.user_id and not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see other people's scorecards.")
    return await service.for_person(session, user_id, on)


@router.get("/team", response_model=TeamPlan)
async def team_plan(session: DbSession, actor: CurrentActor, on: date | None = Query(None)) -> TeamPlan:
    if not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see the team plan.")
    return await service.team(session, on)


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


@router.put("/deals/{deal_id}/credit", response_model=DealCredit)
async def set_deal_credit(deal_id: uuid.UUID, body: DealCredit, session: DbSession, actor: CurrentActor) -> DealCredit:
    """First-year ACV: the deal's AE, admins and the Head of Sales. Founder credit: admins and the Head of Sales, who agree it with the CEO."""
    return await credit.save(session, actor, deal_id, body)
