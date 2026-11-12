"""Sourcing to won as one list: how many accounts passed each step in the period, and what's sitting there now."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import milestones as steps
from gtm.modules.analytics import reach as reach_rules
from gtm.modules.analytics import roster as team
from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.journey_schemas import Attention, FunnelAnswer, JourneyStep, PeopleReached, RepFunnel
from gtm.modules.analytics.journey_tables import account_plan, accounts, drafts, inboxes, people, sourcing, users
from gtm.modules.analytics.reach import Reach
from gtm.modules.analytics.risks import risks
from gtm.modules.analytics.sourcing_view import review_counts, was_researched
from gtm.modules.analytics.vocabulary import WON, Stages, geography_of
from gtm.modules.analytics.window import Window

PARKED = ("not_a_fit", "dnd", "cold")
_ANALYTICS = "/sales-analytics"
_NOTES = {
    "new_accounts": ("New accounts", "Sourcing", "partial", "Accounts created in the period by any route: research, sheets, marketing, the migration. The migration's imports count on the day they ran.", "accounts"),
    "sourced": ("Researched", "Sourcing", "new", "Rows from the Sourcing agent, test rows left out. It only started on 1 Nov.", "sourcing"),
    "assigned": ("Given to an SDR", "Accounts", "partial", "When an SDR was set on the account. The migration's moves count on the day they ran.", "accounts"),
    "prospected": ("Prospected", "Prospecting", "new", "Accounts the Prospecting agent finished. Started on 1 Nov, so older contact work isn't here.", "prospecting"),
    "reached": ("Reached", "Outreach", "solid", "Accounts where someone on the team called, emailed or logged a LinkedIn touch. Imported Instantly history is left out.", "activity"),
    "responded": ("Responded", "Outreach", "partial", "Accounts with a connected call or an email back. LinkedIn replies aren't recorded yet.", "activity"),
    "meeting": ("Meeting booked", "Deals", "solid", "First time the account's deal reached Demo scheduled.", "deals"),
    "demo_done": ("Demo held", "Deals", "solid", "First time the account's deal reached Demo done. It depends on the stage being moved.", "deals"),
    "qualified": ("Qualified", "Deals", "solid", "First time the account's deal reached Qualified.", "deals"),
    "poc": ("POC", "Deals", "solid", "First time the account's deal agreed, ran or finished a POC.", "deals"),
    "commercial": ("Commercial", "Deals", "solid", "First time the account's deal reached Commercial or Workshop / MSA.", "deals"),
    "won": ("Won", "Deals", "solid", "First win on the account, on its real close date when it has one. Test deals left out.", "deals"),
}  # fmt: skip


def many(count: int, noun: str, nouns: str | None = None) -> str:
    return f"{count:,} {noun if count == 1 else nouns or f'{noun}s'}"


def step(key: str, count: int, now: str | None = None) -> JourneyStep:
    label, group, trust, note, tab = _NOTES[key]
    return JourneyStep(key=key, label=label, group=group, count=count, trust=trust, trust_note=note, now=now, to=f"{_ANALYTICS}/{tab}")


async def _account_counts(session: AsyncSession, window: Window, reps: list[uuid.UUID], geographies: set[str]) -> dict[str, int]:
    rows = (await session.execute(
        select(accounts.c.assigned_to_id, accounts.c.sdr_id, accounts.c.region, accounts.c.created_at, accounts.c.sdr_assigned_at, accounts.c.prospected_at)
        .where(accounts.c.deleted_at.is_(None), accounts.c.merged_into_id.is_(None))
    )).all()  # fmt: skip
    mine = [row for row in rows if (not reps or row.assigned_to_id in reps or row.sdr_id in reps) and (not geographies or geography_of(row.region) in geographies)]
    return {
        "new_accounts": sum(row.created_at in window for row in mine),
        "assigned": sum(row.sdr_assigned_at in window for row in mine),
        "prospected": sum(row.prospected_at in window for row in mine),
    }


def build_steps(*, counted: dict[str, int], sourced: int | None, reach: Reach, reps: list[uuid.UUID], items: list[steps.Milestone], window: Window, credit: list[tuple[uuid.UUID, str]], now: dict[str, str]) -> list[JourneyStep]:
    work = reach.everyone(reps)
    rows = [step(key, counted[key], now.get(key)) for key in ("new_accounts",)]
    if sourced is not None:
        rows.append(step("sourced", sourced, now.get("sourced")))
    rows += [step(key, counted[key], now.get(key)) for key in ("assigned", "prospected")]
    rows += [step("reached", len(reach.accounts_of(work.reached)), now.get("reached")), step("responded", len(reach.accounts_of(work.responded)), now.get("responded"))]
    rows += [step(key, steps.count(items, key, window, credit), now.get(key)) for key in ("meeting", "demo_done", "qualified", "poc", "commercial", "won")]
    return rows


async def _now(session: AsyncSession, facts: list[DealFact], stages: Stages, tz: str) -> tuple[dict[str, str], list[Attention]]:
    live = (accounts.c.deleted_at.is_(None), accounts.c.merged_into_id.is_(None))
    parked = accounts.c.account_status.in_(PARKED)
    no_owner, no_owner_parked = (await session.execute(
        select(func.count(), func.count().filter(parked)).select_from(accounts).where(*live, accounts.c.assigned_to_id.is_(None), accounts.c.sdr_id.is_(None))
    )).one()  # fmt: skip
    role_of = dict((await session.execute(select(users.c.id, users.c.role))).all())
    held = (await session.execute(select(accounts.c.sdr_id, func.count()).where(*live, accounts.c.sdr_id.is_not(None)).group_by(accounts.c.sdr_id))).all()
    with_agency = sum(n for sdr, n in held if role_of.get(sdr) == "agency")
    with_sdr = sum(n for _sdr, n in held) - with_agency
    src = dict((await session.execute(select(sourcing.c.status, func.count()).where(sourcing.c.is_test.is_(False)).group_by(sourcing.c.status))).all())
    waiting_src, agency_src, approved, set_aside = review_counts(src)
    older = dict((await session.execute(select(account_plan.c.status, func.count()).group_by(account_plan.c.status))).all()).get("older_review", 0)
    waiting_people = await session.scalar(select(func.count()).select_from(people).where(people.c.prospect_status == "pending_review")) or 0
    waiting_drafts = await session.scalar(select(func.count()).select_from(drafts).where(drafts.c.status == "draft")) or 0
    sent = await session.scalar(select(func.count()).select_from(drafts).where(drafts.c.sent_at.is_not(None))) or 0
    connected = await session.scalar(select(func.count()).select_from(inboxes)) or 0
    answered = next((count.deals for count in (await risks(session, stages, reps=[], geographies=set(), tz=tz)).counts if count.code == "unanswered"), 0)

    in_stage = lambda *names: sum(fact.stage in names for fact in facts)  # noqa: E731
    won = [fact for fact in facts if fact.stage == WON]
    won_value = sum(fact.value or 0 for fact in won)
    now = {
        "new_accounts": f"{many(no_owner, 'account')} with no owner, {no_owner_parked:,} of them parked",
        "sourced": f"{waiting_src:,} waiting for review, {agency_src:,} in agency review",
        "assigned": f"{with_sdr:,} with an SDR, {with_agency:,} with Agency",
        "prospected": f"{waiting_people:,} people waiting for review, {many(older, 'older account')} waiting for a decision",
        "reached": f"{many(waiting_drafts, 'draft')} waiting for approval, {sent:,} sent",
        "responded": f"{many(answered, 'deal')} waiting on our reply",
        "meeting": f"{many(in_stage('discovery_scheduled', 'demo_scheduled'), 'deal')} in Discovery or Demo scheduled",
        "demo_done": f"{many(in_stage('discovery_done', 'demo_done'), 'deal')} in Discovery or Demo done",
        "qualified": f"{many(in_stage('qualified_lead'), 'deal')} in Qualified",
        "poc": f"{many(in_stage('poc_agreed', 'poc_wip', 'poc_done'), 'deal')} in POC",
        "commercial": f"{many(in_stage('commercial_negotiation', 'msa_review', 'workshop'), 'deal')} in Commercial or MSA",
        "won": f"{len(won):,} won so far, ${won_value:,.0f}",
    }
    open_facts = [fact for fact in facts if fact.stage in stages.open]
    no_amount = sum(not fact.value for fact in open_facts)
    attention = [
        Attention(key="inboxes", tone="bad" if not connected and waiting_drafts else "default", text=f"{many(connected, 'sending inbox', 'sending inboxes')} connected, with {many(waiting_drafts, 'draft')} waiting for approval", who="Reps", to=f"{_ANALYTICS}/activity"),
        Attention(key="people", tone="warn" if waiting_people else "default", text=f"{waiting_people:,} people waiting for review before they can be worked", who="SDRs, reviewers", to=f"{_ANALYTICS}/prospecting"),
        Attention(key="sourced", tone="warn" if waiting_src else "default", text=f"{many(waiting_src, 'researched account')} waiting for review, {approved:,} approved, {set_aside:,} set aside", who="Reviewers", to=f"{_ANALYTICS}/sourcing"),
        Attention(key="older", tone="warn" if older else "default", text=f"{many(older, 'older account')} waiting for a decision on prospecting", who="Reviewers", to=f"{_ANALYTICS}/sourcing"),
        Attention(key="amounts", tone="warn" if no_amount else "default", text=f"{no_amount:,} of {len(open_facts):,} open deals have no amount, so pipeline reads low", who="AEs", to=f"{_ANALYTICS}/deals"),
        Attention(key="owner", tone="default", text=f"{many(no_owner, 'account')} with no owner, {no_owner_parked:,} of them parked", who="Reviewers", to=f"{_ANALYTICS}/accounts"),
    ]  # fmt: skip
    return now, attention


async def funnel(session: AsyncSession, facts: list[DealFact], window: Window, stages: Stages, *, reps: list[uuid.UUID], geographies: set[str], tz: str) -> FunnelAnswer:
    reach = await reach_rules.load(session, window.start, window.end, stages, geographies)
    roster = await team.load(session, reach, stages)
    items = await steps.milestones(session, facts)
    wanted = [member for member in roster.everyone if member.id in reps]
    sourced = None
    now: dict[str, str] = {}
    attention: list[Attention] = []
    if not reps:
        in_period = (await session.execute(select(sourcing.c.status, sourcing.c.verdict).where(sourcing.c.is_test.is_(False), sourcing.c.created_at >= window.start, sourcing.c.created_at < window.end))).all()
        sourced = sum(was_researched(row) for row in in_period)
        now, attention = await _now(session, facts, stages, tz)
    rows = build_steps(
        counted=await _account_counts(session, window, reps, geographies), sourced=sourced, reach=reach, reps=reps, items=items, window=window,
        credit=team.pairs(wanted), now=now,
    )  # fmt: skip
    work = reach.everyone(reps)

    def line(member: team.Member) -> RepFunnel:
        mine = reach.by_rep.get(member.id) or reach_rules.Work()
        one = [(member.id, member.role)]
        return RepFunnel(
            id=member.id, name=member.name, role=member.role, reached=len(reach.accounts_of(mine.reached)), responded=len(reach.accounts_of(mine.responded)),
            meeting=steps.count(items, "meeting", window, one), demo_done=steps.count(items, "demo_done", window, one),
            qualified=steps.count(items, "qualified", window, one), won=steps.count(items, "won", window, one),
        )  # fmt: skip

    people_line = PeopleReached(reached=len(work.reached), responded=len(work.responded), positive=reach.positive(work.responded), negative=reach.negative(work.responded))
    by_rep = sorted((line(member) for member in (wanted or roster.everyone)), key=lambda row: (-row.reached, row.name))
    return FunnelAnswer(steps=rows, people=people_line, attention=attention, by_rep=by_rep)
