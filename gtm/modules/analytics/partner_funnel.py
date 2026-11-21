"""Partnerships analytics for the whole funnel, in funnel order: accounts, prospecting, outreach, meetings, deals.

Everything is read from Partnerships' own rows (``company_workspace`` rows of the partner workspace, the partner workspace's campaigns,
meetings and deals) and every stage id, group and stall limit comes from the partner pipeline settings (``p_*``, ``partner_funnel_config``),
never from the Sales stage ids. A Sales row never enters a figure; the tests pair each one with a Sales row to prove it.

Meetings count for the deal's AE, else the account's partner AE, else Unassigned (Rakesh, 14 Nov 2026: the rule of branch
meetings-ownership, kept here as a small function so this module doesn't wait for it).
"""
from __future__ import annotations

import statistics
import uuid
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Any, Iterator

from pydantic import BaseModel, Field
from sqlalchemy import Boolean, String, and_, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import CompanyWorkspaceRecord
from gtm.modules.analytics import campaign_funnel
from gtm.modules.analytics.journey_tables import accounts as companies
from gtm.modules.analytics.journey_tables import users
from gtm.modules.analytics.meeting_counts import SOURCES, _dedupe
from gtm.modules.analytics.window import Window
from gtm.modules.dealcycle import store
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.mailboxes import privacy
from gtm.modules.meetings.work import hidden_ids
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import workspace

PARTNER = workspace.PARTNER
# journey_tables' meetings has no workspace column (Group A owns that file), so this module reads its own.
m = table(
    "meetings", column("id", UUID), column("deal_id", UUID), column("company_id", UUID), column("owner_user_id", UUID), column("scheduled_at"), column("created_at"),
    column("status", String), column("external_source", String), column("attendees", JSONB), column("is_internal", Boolean), column("workspace", String),
)  # fmt: skip
STUCK_LIST_LIMIT = 25
UNASSIGNED = "Unassigned"


class Count(BaseModel):
    key: str
    label: str
    count: int


class AccountsSection(BaseModel):
    total: int = Field(description="Partner accounts now.")
    added: int = Field(description="Added in the window.")
    with_open_deal: int
    without_ae: int
    without_sdr: int
    by_status: list[Count]
    by_tier: list[Count]
    by_ae: list[Count]
    by_sdr: list[Count]


class ProspectingSection(BaseModel):
    people: int = Field(description="People at partner accounts now.")
    found: int = Field(description="Found in the window.")
    found_waiting: int
    found_approved: int
    found_rejected: int
    accounts_with_people: int
    accounts_without_people: int
    with_email: int
    with_phone: int
    with_linkedin: int
    do_not_contact: int


class OutreachLine(BaseModel):
    key: str
    label: str
    sent: int = 0
    replies: int = 0
    positive: int = 0
    negative: int = 0
    dials: int = 0
    connected: int = 0


class OutreachSection(BaseModel):
    total: OutreachLine
    by_channel: list[OutreachLine]
    by_rep: list[OutreachLine]
    campaigns: int = Field(description="Partner campaigns with something in the window.")


class MeetingLine(BaseModel):
    key: str
    label: str
    booked: int = 0
    held: int = 0
    no_show: int = 0
    upcoming: int = 0


class MeetingsSection(BaseModel):
    booked: int = Field(description="Calendar meetings scheduled in the window, not cancelled.")
    held: int
    no_show: int
    upcoming: int = Field(description="Scheduled after today, in the window.")
    unassigned: int
    by_ae: list[MeetingLine]


class DealRep(BaseModel):
    key: str
    label: str
    early: int = 0
    pilot: int = 0
    signed: int = 0
    closed: int = 0
    open_value: float = 0.0
    stuck: int = 0


class StageCycle(BaseModel):
    stage: str
    label: str
    moves: int = Field(description="Deals that left it in the window.")
    median_days: float
    average_days: float


class StuckDeal(BaseModel):
    deal_id: uuid.UUID
    name: str
    stage: str
    label: str
    days: int = Field(description="Business days at the stage.")
    limit: int
    owner: str | None = None
    value: float = 0.0


class DealsSection(BaseModel):
    open: int
    open_value: float
    stuck: int
    by_rep: list[DealRep]
    cycle: list[StageCycle]
    stuck_deals: list[StuckDeal]
    groups: dict[str, str] = Field(description="The stage groups the rep columns follow, from the partner funnel settings.")


class PartnerFunnelAnswer(BaseModel):
    window_days: int
    accounts: AccountsSection
    prospecting: ProspectingSection
    outreach: OutreachSection
    meetings: MeetingsSection
    deals: DealsSection


def credited_ae(deal_ae: uuid.UUID | None, account_ae: uuid.UUID | None) -> uuid.UUID | None:
    """Whose number a meeting is: the deal's AE, else the account's partner AE, else nobody."""
    return deal_ae or account_ae


@contextmanager
def in_partner(session: AsyncSession) -> Iterator[None]:
    """Reads that follow the session's workspace (campaigns, the hidden-meetings rule) read Partnerships, whichever page asked."""
    # Put back what the session itself held (nothing, usually), not the workspace it resolved to: restoring the resolved one pinned the session to it, so a session reused
    # for a later request in another workspace (the tests share one) kept reading Partnerships.
    held = session.info.get("workspace")
    before = workspace.current(session)
    workspace.scope(session, PARTNER)
    try:
        yield
    finally:
        workspace.scope(session, before)
        if held is None:
            session.info.pop("workspace", None)


def _counts(values: Counter[str], labels: dict[str, str] | None = None) -> list[Count]:
    return [Count(key=key, label=(labels or {}).get(key, key), count=n) for key, n in sorted(values.items(), key=lambda item: (-item[1], item[0]))]


def _partner_rows() -> Any:
    """The partner workspace's rows of live companies."""
    return and_(CompanyWorkspaceRecord.workspace == PARTNER, CompanyWorkspaceRecord.company_id.in_(select(companies.c.id).where(companies.c.deleted_at.is_(None), companies.c.merged_into_id.is_(None))))


async def _names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = [i for i in ids if i]
    return dict((await session.execute(select(users.c.id, users.c.name).where(users.c.id.in_(wanted)))).all()) if wanted else {}


async def accounts_section(session: AsyncSession, since: datetime) -> AccountsSection:
    with in_partner(session):  # the company filter reads the workspace the query runs in (analytics/workspace_tables.py)
        return await _accounts_section(session, since)


async def _accounts_section(session: AsyncSession, since: datetime) -> AccountsSection:
    rows = (await session.execute(
        select(CompanyWorkspaceRecord.company_id, CompanyWorkspaceRecord.status, CompanyWorkspaceRecord.tier, CompanyWorkspaceRecord.ae_id, CompanyWorkspaceRecord.sdr_id, CompanyWorkspaceRecord.created_at).where(_partner_rows())
    )).all()  # fmt: skip
    pipeline = await deal_stages.load_for(session, PARTNER)
    closed = pipeline.closed_ids
    open_deal = set((await session.scalars(
        select(DealRecord.company_id).where(DealRecord.workspace == PARTNER, DealRecord.deleted_at.is_(None), DealRecord.stage.not_in(closed), DealRecord.company_id.is_not(None)).execution_options(**workspace.ALL_WORKSPACES)
    )).all())  # fmt: skip
    names = await _names(session, {i for row in rows for i in (row.ae_id, row.sdr_id)})
    status, tier, ae, sdr = Counter(), Counter(), Counter(), Counter()
    for row in rows:
        status[row.status or "active"] += 1
        tier[row.tier or "No tier"] += 1
        ae[names.get(row.ae_id, UNASSIGNED)] += 1
        sdr[names.get(row.sdr_id, UNASSIGNED)] += 1
    return AccountsSection(
        total=len(rows), added=sum(row.created_at >= since for row in rows if row.created_at), with_open_deal=sum(row.company_id in open_deal for row in rows),
        without_ae=sum(row.ae_id is None for row in rows), without_sdr=sum(row.sdr_id is None for row in rows),
        by_status=_counts(status), by_tier=_counts(tier), by_ae=_counts(ae), by_sdr=_counts(sdr),
    )  # fmt: skip


async def prospecting_section(session: AsyncSession, since: datetime) -> ProspectingSection:
    with in_partner(session):
        return await _prospecting_section(session, since)


async def _prospecting_section(session: AsyncSession, since: datetime) -> ProspectingSection:
    partner_ids = select(CompanyWorkspaceRecord.company_id).where(_partner_rows())
    P = ProspectRecord
    status = func.coalesce(P.prospect_status, "none")
    row = (await session.execute(
        select(
            func.count(), func.count().filter(P.created_at >= since), func.count().filter(P.created_at >= since, status == "pending_review"),
            func.count().filter(P.created_at >= since, status == "ready"), func.count().filter(P.created_at >= since, status == "rejected"),
            func.count(func.distinct(P.company_id)), func.count().filter(P.email.is_not(None), P.email != ""), func.count().filter(P.phone.is_not(None), P.phone != ""),
            func.count().filter(P.linkedin_url.is_not(None), P.linkedin_url != ""), func.count().filter(P.do_not_contact.is_(True)),
        ).where(P.company_id.in_(partner_ids))
    )).one()  # fmt: skip
    total_accounts = int(await session.scalar(select(func.count()).select_from(CompanyWorkspaceRecord).where(_partner_rows())) or 0)
    return ProspectingSection(
        people=row[0], found=row[1], found_waiting=row[2], found_approved=row[3], found_rejected=row[4], accounts_with_people=row[5], accounts_without_people=max(total_accounts - row[5], 0),
        with_email=row[6], with_phone=row[7], with_linkedin=row[8], do_not_contact=row[9],
    )  # fmt: skip


def _line(key: str, label: str, sends: list, replies: list) -> OutreachLine:
    messages = [s for s in sends if not s.dial]
    dials = [s for s in sends if s.dial]
    return OutreachLine(
        key=key, label=label, sent=len(messages), replies=len(replies), positive=sum(r.outcome == campaign_funnel.POSITIVE for r in replies),
        negative=sum(r.outcome == campaign_funnel.NEGATIVE for r in replies), dials=len(dials), connected=sum(s.connected for s in dials),
    )  # fmt: skip


async def outreach_section(session: AsyncSession, window: Window) -> OutreachSection:
    """From the funnel facts of Partnerships' campaigns (campaign_funnel), so a number here is the one on the Campaigns funnel."""
    with in_partner(session):
        found = await campaign_funnel.facts(session, window, [], by_answers=False)  # Partnerships keeps its own rule: a reply is an enrolment's replied_at
    names = await _names(session, {x.rep_id for x in (*found.sends, *found.replies)})
    channels = sorted({x.kind for x in (*found.sends, *found.replies) if x.kind})
    reps = sorted({x.rep_id for x in (*found.sends, *found.replies)}, key=lambda r: (names.get(r, "~"), str(r)))
    active = {seq for seq in found.names if any(s.sequence_id == seq for s in found.sends) or any(r.sequence_id == seq for r in found.replies) or found.active.get(seq)}
    return OutreachSection(
        total=_line("all", "All outreach", found.sends, found.replies),
        by_channel=[_line(kind, kind.title(), [s for s in found.sends if s.kind == kind], [r for r in found.replies if r.kind == kind]) for kind in channels],
        by_rep=[_line(str(rep), names.get(rep, "No rep"), [s for s in found.sends if s.rep_id == rep], [r for r in found.replies if r.rep_id == rep]) for rep in reps],
        campaigns=len(active),
    )  # fmt: skip


async def meetings_section(session: AsyncSession, window: Window, now: datetime) -> MeetingsSection:
    with in_partner(session):
        rows = (await session.execute(
            select(m).where(
                m.c.workspace == PARTNER, m.c.is_internal.is_(False), or_(m.c.company_id.is_not(None), m.c.deal_id.is_not(None)), m.c.scheduled_at >= window.start, m.c.scheduled_at < window.end,
                or_(m.c.status.is_(None), m.c.status != "cancelled"), m.c.id.not_in(hidden_ids()), privacy.meeting_mapped(m),
            )
        )).all()
    kept = [row for row in _dedupe(list(rows)) if (row.external_source or "").strip().lower() in SOURCES]
    deal_ids = {row.deal_id for row in kept if row.deal_id}
    deal_ae = dict((await session.execute(select(DealRecord.id, DealRecord.assigned_to_id).where(DealRecord.id.in_(deal_ids)).execution_options(**workspace.ALL_WORKSPACES))).all()) if deal_ids else {}
    company_ids = {row.company_id for row in kept if row.company_id}
    account_ae = dict((await session.execute(
        select(CompanyWorkspaceRecord.company_id, CompanyWorkspaceRecord.ae_id).where(CompanyWorkspaceRecord.workspace == PARTNER, CompanyWorkspaceRecord.company_id.in_(company_ids))
    )).all()) if company_ids else {}  # fmt: skip
    names = await _names(session, set(deal_ae.values()) | set(account_ae.values()))
    lines: dict[uuid.UUID | None, MeetingLine] = {}
    for row in kept:
        ae = credited_ae(deal_ae.get(row.deal_id), account_ae.get(row.company_id))
        line = lines.setdefault(ae, MeetingLine(key=str(ae) if ae else "none", label=names.get(ae, UNASSIGNED) if ae else UNASSIGNED))
        line.booked += 1
        if row.status == "completed":
            line.held += 1
        elif row.status == "no_show":
            line.no_show += 1
        elif row.scheduled_at > now:
            line.upcoming += 1
    ordered = sorted(lines.values(), key=lambda line: (line.key == "none", -line.booked, line.label))
    return MeetingsSection(
        booked=sum(line.booked for line in ordered), held=sum(line.held for line in ordered), no_show=sum(line.no_show for line in ordered), upcoming=sum(line.upcoming for line in ordered),
        unassigned=lines[None].booked if None in lines else 0, by_ae=ordered,
    )  # fmt: skip


async def deals_section(session: AsyncSession, window: Window, now: datetime) -> DealsSection:
    pipeline = await deal_stages.load_for(session, PARTNER)
    closed = pipeline.closed_ids
    group_of = {stage_id: bucket for bucket in ("tofu", "mofu", "bofu") for stage_id in pipeline.funnel.get(bucket, [])}
    deals = (await session.execute(
        select(DealRecord.id, DealRecord.name, DealRecord.stage, DealRecord.assigned_to_id, DealRecord.stage_entered_at, DealRecord.value, DealRecord.first_year_acv).where(DealRecord.workspace == PARTNER, DealRecord.deleted_at.is_(None)).execution_options(**workspace.ALL_WORKSPACES)
    )).all()  # fmt: skip
    names = await _names(session, {row.assigned_to_id for row in deals})
    reps: dict[uuid.UUID | None, DealRep] = {}
    stuck: list[StuckDeal] = []
    open_count, open_value = 0, 0.0
    for row in deals:
        rep = reps.setdefault(row.assigned_to_id, DealRep(key=str(row.assigned_to_id) if row.assigned_to_id else "none", label=names.get(row.assigned_to_id, UNASSIGNED)))
        value = float(Decimal(row.first_year_acv or row.value or 0))
        if row.stage in closed:
            rep.closed += 1
            continue
        open_count, open_value, rep.open_value = open_count + 1, open_value + value, rep.open_value + value
        bucket = group_of.get(row.stage, "tofu")
        if bucket == "bofu":
            rep.signed += 1
        elif bucket == "mofu":
            rep.pilot += 1
        else:
            rep.early += 1
        limit = pipeline.stall_threshold(row.stage)
        if limit is not None and row.stage_entered_at is not None and store.business_days_between(row.stage_entered_at, now) > limit:
            rep.stuck += 1
            stuck.append(StuckDeal(deal_id=row.id, name=row.name, stage=row.stage, label=pipeline.label(row.stage), days=store.business_days_between(row.stage_entered_at, now), limit=limit, owner=names.get(row.assigned_to_id), value=value))
    stuck.sort(key=lambda deal: (-(deal.days - deal.limit), deal.name))
    return DealsSection(
        open=open_count, open_value=open_value, stuck=len(stuck), by_rep=sorted(reps.values(), key=lambda r: (r.key == "none", -(r.early + r.pilot + r.signed), r.label)),
        cycle=await _cycle(session, pipeline, window), stuck_deals=stuck[:STUCK_LIST_LIMIT], groups={"early": "tofu", "pilot": "mofu", "signed": "bofu"},
    )  # fmt: skip


async def _cycle(session: AsyncSession, pipeline: deal_stages.PipelineSettings, window: Window) -> list[StageCycle]:
    """Days a deal sat at each partner stage before moving on, for the moves made in the window (one query)."""
    moves = (await session.execute(
        select(StageHistoryRecord.deal_id, StageHistoryRecord.to_stage, StageHistoryRecord.changed_at).join(DealRecord, DealRecord.id == StageHistoryRecord.deal_id)
        .where(DealRecord.workspace == PARTNER, DealRecord.deleted_at.is_(None)).order_by(StageHistoryRecord.deal_id, StageHistoryRecord.changed_at).execution_options(**workspace.ALL_WORKSPACES)
    )).all()  # fmt: skip
    by_deal: dict[uuid.UUID, list] = defaultdict(list)
    for move in moves:
        by_deal[move.deal_id].append(move)
    spent: dict[str, list[float]] = defaultdict(list)
    for history in by_deal.values():
        for before, after in zip(history, history[1:]):
            if after.changed_at in window and before.to_stage != after.to_stage:
                spent[before.to_stage].append((after.changed_at - before.changed_at).total_seconds() / 86400)
    return [
        StageCycle(stage=stage.id, label=stage.label, moves=len(spent[stage.id]), median_days=round(statistics.median(spent[stage.id]), 1), average_days=round(statistics.fmean(spent[stage.id]), 1))
        for stage in pipeline.stages if stage.id in spent
    ]  # fmt: skip


async def partner_funnel(session: AsyncSession, window: Window, window_days: int, now: datetime) -> PartnerFunnelAnswer:
    return PartnerFunnelAnswer(
        window_days=window_days, accounts=await accounts_section(session, window.start), prospecting=await prospecting_section(session, window.start),
        outreach=await outreach_section(session, window), meetings=await meetings_section(session, window, now), deals=await deals_section(session, window, now),
    )  # fmt: skip
