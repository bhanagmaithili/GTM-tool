from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import cohorts as cohort_view
from gtm.modules.analytics.accounts_view import accounts_view
from gtm.modules.analytics.activity_view import activity_view
from gtm.modules.analytics.deals_view import deals_view
from gtm.modules.analytics.facts import DealFact, deal_facts
from gtm.modules.analytics import meeting_rows
from gtm.modules.analytics.meeting_schemas import MeetingKind, OutreachMeetings
from gtm.modules.analytics import campaign_breakup, campaign_extras, campaign_funnel, drill_links
from gtm.modules.analytics.funnel_schemas import CampaignBreakups, CampaignDetail, CampaignFunnel, FunnelPeople, Measure, NoCampaignMeetings
from gtm.modules.analytics.forecast import forecast
from gtm.modules.analytics.funnel import funnel
from gtm.modules.analytics.journey_schemas import AccountsAnswer, ActivityAnswer, DealsAnswer, FunnelAnswer, MineAnswer, ProspectingAnswer, SourcingAnswer
from gtm.modules.analytics.mine import mine
from gtm.modules.plan.activity_rows import QuotaActivityRows
from gtm.modules.analytics.partner_funnel import PartnerFunnelAnswer, partner_funnel
from gtm.modules.analytics.partner_mine import PartnerMine, partner_mine
from gtm.modules.analytics.partners_view import PartnersAnswer, partners_view
from gtm.modules.analytics.movement import movement
from gtm.modules.analytics.outcomes import outcomes
from gtm.modules.analytics.prospecting_view import prospecting_view
from gtm.modules.analytics.risks import risks
from gtm.modules.analytics.schemas import Cohorts, Forecast, ForecastPeriod, Movement, Outcomes, Risks
from gtm.modules.analytics.sourcing_view import sourcing_view
from gtm.modules.analytics.vocabulary import Stages, load_stages, wanted_geographies
from gtm.modules.analytics.window import Window, analytics_settings, resolve, zone, zone_for
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/analytics", tags=["analytics"])


@dataclass(frozen=True)
class Scope:
    window: Window
    reps: list[uuid.UUID]
    geographies: set[str]
    tz: str
    stages: Stages

    async def facts(self, session: AsyncSession) -> list[DealFact]:
        return await deal_facts(session, self.stages, reps=self.reps, geographies=self.geographies)


async def scope(
    session: DbSession,
    _actor: CurrentActor,
    window_days: Annotated[int, Query(ge=1, le=36500, description="The last N days, today included, in the workspace's time zone.")] = 7,
    from_date: date | None = None,
    to_date: date | None = None,
    rep_id: Annotated[list[uuid.UUID], Query(description="AEs: deals they own.")] = [],
    geography: Annotated[list[str], Query(description="America, Rest of the World or unassigned.")] = [],
    tz: Annotated[str | None, Query(max_length=64, description="Count the days in this time zone instead of the workspace's. Only the Sales review sends it.")] = None,
) -> Scope:
    tz = zone_for(await analytics_settings(session), tz)
    return Scope(resolve(window_days, from_date, to_date, tz), rep_id, wanted_geographies(geography), tz.key, await load_stages(session))


InScope = Annotated[Scope, Depends(scope)]


async def team_viewer(actor: CurrentActor) -> Actor:
    """AEs and SDRs see their own numbers (My numbers), unless they've been given everyone's scorecards."""
    if actor.role in {"ae", "sdr", "agency"} and not actor.can("view_team_scorecards"):
        raise Forbidden("Your role sees your own numbers, not the team's.")
    return actor


TeamViewer = Annotated[Actor, Depends(team_viewer)]


@router.get("/outcomes", response_model=Outcomes)
async def get_analytics_outcomes(session: DbSession, s: InScope) -> Outcomes:
    """New pipeline, wins, losses, win rate, cycle and won value: the period, the one before, by source and by AE."""
    return await outcomes(session, await s.facts(session), s.window, s.stages)


@router.get("/cohorts", response_model=Cohorts)
async def get_analytics_cohorts(session: DbSession, s: InScope, months: Annotated[int, Query(ge=2, le=12)] = 6) -> Cohorts:
    """Deals by the month they were created, followed to every stage they reached; the period filter doesn't apply."""
    return cohort_view.cohorts(await s.facts(session), s.stages, ZoneInfo(s.tz), months)


@router.get("/risks", response_model=Risks)
async def get_analytics_risks(session: DbSession, s: InScope) -> Risks:
    """Open deals flagged stuck, past their date, without one, untouched or pushed, each with its reasons."""
    return await risks(session, s.stages, reps=[str(r) for r in s.reps], geographies=s.geographies, tz=s.tz)


@router.get("/movement", response_model=Movement)
async def get_analytics_movement(session: DbSession, s: InScope) -> Movement:
    """What changed in the period: new, advanced, won, lost, pushed, and amounts raised or cut."""
    return await movement(session, await s.facts(session), s.window, s.stages)


@router.get("/forecast", response_model=Forecast)
async def get_analytics_forecast(
    session: DbSession,
    s: InScope,
    period: ForecastPeriod = "month",
    offset: Annotated[int, Query(ge=-12, le=12, description="0 is the current period, 1 the next, -1 the last.")] = 0,
) -> Forecast:
    """Won so far, then the open deals closing in a calendar week, month or quarter by forecast category, by AE and by stage."""
    return await forecast(session, await s.facts(session), s.stages, period=period, offset=offset,
                          reps=[str(r) for r in s.reps], geographies=s.geographies, tz=s.tz)  # fmt: skip


@router.get("/funnel", response_model=FunnelAnswer)
async def get_analytics_funnel(session: DbSession, s: InScope, _viewer: TeamViewer) -> FunnelAnswer:
    """Sourcing to won: how many accounts passed each step in the period, what's sitting there now, and who's moving what."""
    facts = await deal_facts(session, s.stages, reps=[], geographies=s.geographies)
    return await funnel(session, facts, s.window, s.stages, reps=s.reps, geographies=s.geographies, tz=s.tz)


@router.get("/sourcing", response_model=SourcingAnswer)
async def get_analytics_sourcing(session: DbSession, s: InScope, _viewer: TeamViewer) -> SourcingAnswer:
    """What the Sourcing agent found in the period, where from and what it cost, and what's waiting on the reviewers now."""
    return await sourcing_view(session, s.window)


@router.get("/accounts", response_model=AccountsAnswer)
async def get_analytics_accounts(session: DbSession, s: InScope, _viewer: TeamViewer) -> AccountsAnswer:
    """Who holds which accounts now and how many are being worked; the period doesn't apply."""
    return await accounts_view(session, s.stages, reps=s.reps, geographies=s.geographies)


@router.get("/prospecting", response_model=ProspectingAnswer)
async def get_analytics_prospecting(session: DbSession, s: InScope, _viewer: TeamViewer) -> ProspectingAnswer:
    """Whether the people behind the accounts are there, reachable and reviewed now; the period doesn't apply."""
    return await prospecting_view(session, reps=s.reps, geographies=s.geographies)


@router.get("/activity", response_model=ActivityAnswer)
async def get_analytics_activity(session: DbSession, s: InScope, _viewer: TeamViewer) -> ActivityAnswer:
    """What each SDR and AE did in the period and what came back, then the campaigns."""
    facts = await deal_facts(session, s.stages, reps=[], geographies=s.geographies)
    return await activity_view(session, facts, s.window, s.stages, reps=s.reps, geographies=s.geographies)


def _own_or_all(actor: Actor, s: Scope) -> list[uuid.UUID]:
    """An AE or SDR without everyone's scorecards sees the campaigns they send; the rest see who they pick."""
    return [actor.user_id] if _only_own(actor) else s.reps


def _only_own(actor: Actor) -> bool:
    return actor.role in {"ae", "sdr", "agency"} and not actor.can("view_team_scorecards")


@router.get("/campaigns/funnel", response_model=CampaignFunnel)
async def get_analytics_campaign_funnel(session: DbSession, s: InScope, actor: CurrentActor) -> CampaignFunnel:
    """Every campaign side by side: sent, replies, positive, negative and the meetings booked from positive replies. No opens or clicks."""
    return await campaign_funnel.funnel(session, s.window, _own_or_all(actor, s))


@router.get("/campaigns/no-campaign-meetings", response_model=NoCampaignMeetings)
async def get_analytics_no_campaign_meetings(session: DbSession, s: InScope, actor: CurrentActor) -> NoCampaignMeetings:
    """The meetings booked in the period that no campaign reply led to: the list behind the No campaign row."""
    reps = _own_or_all(actor, s)
    if reps:  # the row is the whole team's: a rep filter, or someone who only sees their own campaigns, gets none of it (as the funnel's No campaign row is None for them)
        return NoCampaignMeetings(total=0, meetings=[])
    found = await campaign_funnel.facts(session, s.window, reps)
    return await campaign_extras.no_campaign_list(session, s.window, {r.meeting_id for r in found.replies if r.meeting_id})


@router.get("/campaigns/breakup", response_model=CampaignBreakups)
async def get_analytics_campaign_breakup(
    session: DbSession, s: InScope, actor: CurrentActor,
    parent: Annotated[list[str], Query(min_length=1, max_length=60, description="The rows that are open: '<campaign id or all>~<row key>'.")],
    depth: Annotated[Literal["channel", "rep"], Query(description="rep: each channel by rep too. Someone who only sees their own campaigns gets channels only.")] = "rep",
) -> CampaignBreakups:  # fmt: skip
    """The open rows of the funnel by channel, then by rep, in the same columns. The lines add up to the row."""
    return await campaign_breakup.breakups(session, s.window, _own_or_all(actor, s), parent, rep_level=depth == "rep" and not _only_own(actor))


@router.get("/campaigns/{sequence_id}/funnel", response_model=CampaignDetail)
async def get_analytics_campaign_detail(session: DbSession, s: InScope, actor: CurrentActor, sequence_id: uuid.UUID) -> CampaignDetail:
    """One campaign by step and by rep with channel, in the same columns."""
    found = await campaign_funnel.detail(session, s.window, _own_or_all(actor, s), sequence_id)
    if found is None:
        raise NotFound("That campaign isn't in this workspace.")
    return found


@router.get("/campaigns/{sequence_id}/people", response_model=FunnelPeople)
async def get_analytics_campaign_people(
    session: DbSession, s: InScope, actor: CurrentActor, sequence_id: uuid.UUID, measure: Measure, key: Annotated[str | None, Query(max_length=200, description="A row's key from the funnel, or a channel or rep line's under it.")] = None,
) -> FunnelPeople:  # fmt: skip
    """The people behind a number on the funnel: the same set the number counts."""
    return await campaign_funnel.people(session, s.window, _own_or_all(actor, s), sequence_id, measure, key)


@router.get("/deals", response_model=DealsAnswer)
async def get_analytics_deals(session: DbSession, s: InScope, _viewer: TeamViewer) -> DealsAnswer:
    """The open pipeline now by how real it is, its momentum, and the period's wins and losses."""
    facts = await deal_facts(session, s.stages, reps=[], geographies=s.geographies)
    return await deals_view(session, facts, s.window, s.stages, reps=s.reps)


@router.get("/partners", response_model=PartnersAnswer)
async def get_analytics_partners(
    session: DbSession, actor: CurrentActor, window_days: Annotated[int, Query(ge=1, le=36500, description="The last N days, today included.")] = 90,
) -> PartnersAnswer:  # fmt: skip
    """Partnerships' numbers (spec 46.9): sourced and approved, first meetings, partners per stage, pilots, signed, enabled, and what partners brought in. For anyone working in Partnerships."""
    if not actor.can("partner_workspace"):
        raise Forbidden("Partnerships isn't part of your role.")
    return await partners_view(session, window_days, utc_now_naive())


@router.get("/partners/funnel", response_model=PartnerFunnelAnswer)
async def get_analytics_partner_funnel(
    session: DbSession, actor: CurrentActor, window_days: Annotated[int, Query(ge=1, le=36500, description="The last N days, today included, in the workspace's time zone.")] = 90,
) -> PartnerFunnelAnswer:  # fmt: skip
    """Partnerships' whole funnel in order: accounts, prospecting, outreach, meetings and deals (per AE, cycle time, stuck). Partner rows only."""
    if not actor.can("partner_workspace"):
        raise Forbidden("Partnerships isn't part of your role.")
    now = utc_now_naive()
    window = resolve(window_days, None, None, zone(await analytics_settings(session)), now)
    return await partner_funnel(session, window, window_days, now)


@router.get("/partners/mine", response_model=PartnerMine)
async def get_analytics_partners_mine(session: DbSession, s: InScope, actor: CurrentActor) -> PartnerMine:
    """A partner rep's own numbers, from Partnerships' accounts, deals, meetings and campaigns only. Actuals: no per-person target."""
    if not actor.can("partner_workspace"):
        raise Forbidden("Partnerships analytics are for people who work in Partnerships.")
    return await partner_mine(session, s.window, me=actor.user_id)


@router.get("/mine/activity-rows", response_model=QuotaActivityRows)
async def get_analytics_mine_activity(
    session: DbSession, s: InScope, actor: CurrentActor, kind: Literal["calls", "emails", "email_replies", "email_bounced", "linkedin_connects", "linkedin_accepted", "linkedin_messages", "linkedin_replies", "responded"], user_id: uuid.UUID | None = None, connected: bool = False,
    tone: Literal["positive", "negative"] | None = Query(None, description="Of the people who wrote back, those whose latest outcome is positive, or negative."),
    q: str | None = Query(None, max_length=100, description="Search a person's name or company, a subject or the text."), channel: Literal["email", "linkedin", "call", "other"] | None = None,
    offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=200),
) -> QuotaActivityRows:  # fmt: skip
    """The calls, emails or LinkedIn touches behind a tile on My numbers, newest first (the first 200; ``total`` is the tile's number)."""
    return await drill_links.activity_rows(session, actor, kind, user_id, s.window, connected=connected, tone=tone, q=q, channel=channel, offset=offset, limit=limit)


@router.get("/mine/outreach-meetings", response_model=OutreachMeetings)
async def get_analytics_outreach_meetings(
    session: DbSession, s: InScope, actor: CurrentActor, kind: MeetingKind, user_id: uuid.UUID | None = None, team: bool = Query(False, description="Every meeting of the whole team, each once (admins and the Head of Sales)."),
) -> OutreachMeetings:
    """The first meetings from outreach behind a number in the Meetings booked / Meetings in period columns. Your own, or anyone's with the right to see every scorecard."""
    return await meeting_rows.rows(session, actor, user_id, s.window, kind, team)


@router.get("/activity/team-rows", response_model=QuotaActivityRows)
async def get_analytics_team_activity(
    session: DbSession, s: InScope, actor: CurrentActor, kind: Literal["calls", "emails", "email_replies", "email_bounced", "linkedin_connects", "linkedin_accepted", "linkedin_messages", "linkedin_replies", "responded"],
    connected: bool = Query(False, description="Only calls that connected."), tone: Literal["positive", "negative"] | None = Query(None, description="Of the people who wrote back, those whose latest outcome is positive, or negative."),
    q: str | None = Query(None, max_length=100, description="Search a person's name or company, a subject or the text."), channel: Literal["email", "linkedin", "call", "other"] | None = None,
    offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=200),
) -> QuotaActivityRows:  # fmt: skip
    """The lines behind a number on the Activity tab's team line, newest first (``all_total`` is the line's number). Admins and the Head of Sales."""
    return await drill_links.team_activity_rows(session, actor, kind, s.window, connected=connected, tone=tone, q=q, channel=channel, offset=offset, limit=limit)


@router.get("/activity/unassigned-rows", response_model=QuotaActivityRows)
async def get_analytics_unassigned_activity(
    session: DbSession, s: InScope, actor: CurrentActor, q: str | None = Query(None, max_length=100, description="Search a person's name or company, a subject or the text."),
    channel: Literal["email", "linkedin", "call", "other"] | None = None, offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=200),
) -> QuotaActivityRows:  # fmt: skip
    """The calls, emails and LinkedIn touches that count for nobody's row (no owner on the account, or no account), newest first. Admins and the Head of Sales."""
    return await drill_links.unassigned_rows(session, actor, s.window, s.geographies, q=q, channel=channel, offset=offset, limit=limit)


@router.get("/mine", response_model=MineAnswer)
async def get_analytics_mine(session: DbSession, s: InScope, actor: CurrentActor) -> MineAnswer:
    """The signed-in person's own numbers. Nobody else's."""
    facts = await deal_facts(session, s.stages, reps=[], geographies=set())
    return await mine(session, facts, s.window, s.stages, me=actor.user_id)
