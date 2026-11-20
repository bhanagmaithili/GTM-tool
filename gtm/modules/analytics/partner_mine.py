"""A partner rep's own page (group D, 14 Nov 2026): what they did, what came back, what is waiting on them, and where their partner deals stand. Nobody else's numbers.

Every figure is the Partnerships workspace's: people at partner accounts only, the partner owners on ``company_workspace`` (AE and SDR), partner deals by the
p_* stages (``partner_stages`` config, never a Sales stage id), partner meetings, campaign drafts and tasks of the partner workspace. Actuals only: a per-person partner
target is Rakesh's to set, so none is shown. The session is put in Partnerships whatever header the request came with.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord as A
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.accounts.partner_vocabulary import MOVED_TO_SALES, STOPPED
from gtm.modules.analytics.partner_funnel import in_partner
from gtm.modules.analytics import reach as reach_rules
from gtm.modules.analytics.partners_view import MILESTONES
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.analytics.window import Window
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord as D
from gtm.modules.deals.models import StageHistoryRecord as H
from gtm.modules.outreach.models import OutreachDraftRecord as Draft
from gtm.modules.partner_accounts import reads
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.sequences.models import EnrollmentRecord as E
from gtm.modules.meetings.repo import meetings as m
from gtm.modules.tasks.repo import tasks as T
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive

QUIET_DAYS = 30


class PartnerActivity(BaseModel):
    reached: int = Field(description="People at partner accounts the rep called, emailed or messaged on LinkedIn in the period.")
    responded: int
    positive: int
    negative: int
    calls: int
    connected: int
    emails: int
    email_replies: int = Field(0, description="Different people who emailed back: part of responded.")
    linkedin_replies: int = Field(0, description="Different people who wrote back on LinkedIn: part of responded.")
    linkedin: int = Field(description="LinkedIn touches the rep logged or marked sent on people at partner accounts.")
    accepted: int = Field(description="Of those, the ones the log says were accepted or answered.")
    meetings_booked: int = Field(description="Partner meetings put on the calendar in the period for an account the rep is the partner AE or SDR of (or that they own).")
    meetings_held: int = Field(description="Partner meetings of the rep's in the period that happened: logged Held.")


class PartnerMilestone(BaseModel):
    key: str
    label: str
    reached: int = Field(description="Partner deals of the rep that reached it in the period.")


class PartnerStageRow(BaseModel):
    stage: str
    label: str
    deals: int
    value: Decimal


class PartnerWaiting(BaseModel):
    key: str
    text: str
    count: int
    to: str


class PartnerMine(BaseModel):
    role: str = Field(description="ae when the rep is the partner AE of any account, else sdr.")
    activity: PartnerActivity
    milestones: list[PartnerMilestone]
    accounts: int = Field(description="Partner accounts the rep is the AE or SDR of, not Not a fit or Do not contact.")
    accounts_with_deal: int
    people: int
    people_mailable: int
    people_verified: int
    people_phone: int
    deals: list[PartnerStageRow]
    waiting: list[PartnerWaiting]


def _mine(me: uuid.UUID):
    return or_(W.ae_id == me, W.sdr_id == me)


async def partner_mine(session: AsyncSession, window: Window, *, me: uuid.UUID, now: datetime | None = None) -> PartnerMine:
    with in_partner(session):  # and back to what the session held: a session reused for a later request must not stay pinned to Partnerships
        return await _partner_mine(session, window, me=me, now=now)


async def partner_account_ids(session: AsyncSession) -> set[uuid.UUID]:
    """The partner accounts the numbers count: Partnerships' own, leaving out the ones moved to Sales. The lists behind the page's figures read the same set."""
    return set((await session.scalars(select(W.company_id).where(W.workspace == workspace.PARTNER, func.coalesce(W.status, "") != MOVED_TO_SALES))).all())


async def _partner_mine(session: AsyncSession, window: Window, *, me: uuid.UUID, now: datetime | None = None) -> PartnerMine:
    now = now or utc_now_naive()
    everywhere = workspace.ALL_WORKSPACES
    partner_accounts = await partner_account_ids(session)
    stages = await load_stages(session)
    reach = await reach_rules.load(session, window.start, window.end, stages, within=partner_accounts)
    work = reach.by_rep.get(me) or reach_rules.Work()
    responded = work.responded

    held = (await session.execute(select(W.company_id, W.ae_id).where(W.workspace == workspace.PARTNER, _mine(me), func.coalesce(W.status, "").not_in(tuple(STOPPED))))).all()
    held_ids = {row.company_id for row in held}
    role = "ae" if any(row.ae_id == me for row in held) else "sdr"
    pipeline = await deal_stages.load_for(session, workspace.PARTNER)
    closed = [stage.id for stage in pipeline.stages if stage.group != "active"]
    mine_deals = or_(D.assigned_to_id == me, D.sdr_id == me)
    deals = (await session.execute(
        select(D.stage, func.count(), func.coalesce(func.sum(func.coalesce(D.first_year_acv, D.value)), 0))
        .where(D.workspace == workspace.PARTNER, D.deleted_at.is_(None), mine_deals, D.stage.not_in(closed)).group_by(D.stage).execution_options(**everywhere)
    )).all()  # fmt: skip
    counted = {stage: (n, Decimal(value)) for stage, n, value in deals}
    rows = [PartnerStageRow(stage=stage.id, label=stage.label, deals=counted[stage.id][0], value=counted[stage.id][1]) for stage in pipeline.stages if stage.id in counted]
    rows += [PartnerStageRow(stage=stage, label=stage.replace("_", " "), deals=n, value=value) for stage, (n, value) in sorted(counted.items()) if stage not in {stage.id for stage in pipeline.stages}]
    with_deal = set((await session.scalars(select(D.company_id).where(D.workspace == workspace.PARTNER, D.deleted_at.is_(None), mine_deals, D.stage.not_in(closed), D.company_id.in_(list(held_ids) or [uuid.uuid4()])).execution_options(**everywhere))).all())

    reached = dict((await session.execute(
        select(H.to_stage, func.count(func.distinct(H.deal_id))).join(D, D.id == H.deal_id)
        .where(D.workspace == workspace.PARTNER, D.deleted_at.is_(None), mine_deals, H.changed_at >= window.start, H.changed_at < window.end, H.to_stage.in_([stage for _, _, stage in MILESTONES])).group_by(H.to_stage).execution_options(**everywhere)
    )).tuples().all())  # fmt: skip

    # Partner meetings: the workspace's own, on an account the rep holds as partner AE or SDR, or on their own calendar.
    ours = and_(m.c.is_internal.is_(False), or_(m.c.status.is_(None), m.c.status != "cancelled"), m.c.workspace == workspace.PARTNER)
    mine_meeting = or_(m.c.owner_user_id == me, m.c.company_id.in_(list(held_ids) or [uuid.uuid4()]))
    booked = await session.scalar(select(func.count()).select_from(m).where(ours, mine_meeting, m.c.created_at >= window.start, m.c.created_at < window.end)) or 0
    happened = await session.scalar(select(func.count()).select_from(m).where(ours, mine_meeting, m.c.status == "completed", m.c.scheduled_at >= window.start, m.c.scheduled_at < window.end)) or 0

    people = (await session.execute(select(P.email, P.do_not_contact, P.email_status, P.phone, P.prospect_status).where(P.company_id.in_(list(held_ids) or [uuid.uuid4()])))).all()
    drafts = await session.scalar(
        select(func.count()).select_from(Draft.__table__.join(E.__table__, E.id == Draft.enrollment_id)).where(Draft.status == "draft", E.sender_id == me, workspace.mine(E.workspace))
    ) or 0  # fmt: skip
    overdue = await session.scalar(select(func.count()).select_from(T).where(T.c.assigned_to_id == me, T.c.status == "open", T.c.due_at < now, workspace.mine(T.c.workspace))) or 0
    review = await session.scalar(select(func.count()).select_from(P).where(P.sdr_id == me, P.prospect_status == "pending_review", P.company_id.in_(list(partner_accounts) or [uuid.uuid4()]))) or 0
    unstarted = await reads.no_campaign_count(session, me, has_prospects=True)
    quiet = len((await session.execute(
        select(A.id).join(W, (W.company_id == A.id) & (W.workspace == workspace.PARTNER)).where(A.deleted_at.is_(None), _mine(me), func.coalesce(W.status, "").not_in(tuple(STOPPED)), A.id.in_(select(P.company_id).where(P.company_id.is_not(None))),
            func.coalesce(reads.last_touch_subquery(A.id), datetime(1970, 1, 1)) < now - timedelta(days=QUIET_DAYS))
    )).all()) if held_ids else 0  # fmt: skip
    waiting = [
        PartnerWaiting(key="drafts", text=f"{drafts} campaign {'draft' if drafts == 1 else 'drafts'} to approve", count=drafts, to="/partners/review-send"),
        PartnerWaiting(key="overdue", text=f"{overdue} overdue {'task' if overdue == 1 else 'tasks'}", count=overdue, to="/partners/my-day"),
        PartnerWaiting(key="people", text=f"{review} people waiting for your review", count=review, to="/partners/prospects"),
        PartnerWaiting(key="no_campaign", text=f"{unstarted} {'account' if unstarted == 1 else 'accounts'} with people and no campaign yet", count=unstarted, to="/partners/accounts?no_campaign=1&mine=1"),
        PartnerWaiting(key="quiet", text=f"{quiet} {'account' if quiet == 1 else 'accounts'} with no touch in {QUIET_DAYS} days", count=quiet, to="/partners/accounts?mine=1"),
    ]  # fmt: skip
    return PartnerMine(
        role=role,
        activity=PartnerActivity(
            reached=len(work.reached), responded=len(responded), positive=reach.positive(responded), negative=reach.negative(responded), calls=work.calls, connected=work.connected, emails=work.emails, email_replies=len(work.email_replied), linkedin_replies=len(work.linkedin_replied),
            linkedin=work.linkedin, accepted=work.accepted, meetings_booked=booked, meetings_held=happened,
        ),
        milestones=[PartnerMilestone(key=key, label=label, reached=int(reached.get(stage, 0))) for key, label, stage in MILESTONES],
        accounts=len(held_ids), accounts_with_deal=len(with_deal), people=len(people), people_mailable=sum(bool(p.email) and not p.do_not_contact for p in people),
        people_verified=sum(p.email_status == "valid" for p in people), people_phone=sum(bool(p.phone) for p in people), deals=rows, waiting=[item for item in waiting if item.count],
    )  # fmt: skip
