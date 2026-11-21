"""One rep's own page: what they did, what came back, what's waiting on them, and where their deals stand. Nobody else's numbers."""
from __future__ import annotations

import uuid
from collections import Counter

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import accounts_view, drill, outreach_meetings, funnel as funnel_view, meeting_counts, prospecting_view, reach as reach_rules
from gtm.modules.analytics import milestones as steps
from gtm.modules.analytics import roster as team
from gtm.modules.analytics.activity_view import activity_row, overdue_tasks, waiting_drafts, weekly_targets
from gtm.modules.analytics.deals_view import momentum_of, stage_rows
from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.funnel import many
from gtm.modules.analytics.journey_schemas import MineAnswer, MyAttainment, Waiting
from gtm.modules.analytics.vocabulary import WON, Stages
from gtm.modules.analytics.window import Window
from gtm.modules.plan import attainment
from gtm.platform import workspace


async def mine(session: AsyncSession, facts: list[DealFact], window: Window, stages: Stages, *, me: uuid.UUID) -> MineAnswer:
    person = await drill.who(session, me)
    role = person.role
    ae = role == "ae"
    member = team.Member(me, person.name, role)
    reach = await reach_rules.load(session, window.start, window.end, stages)
    items = await steps.milestones(session, facts)
    meetings = await meeting_counts.counts(session, window, facts, stages)
    overdue, drafts = await overdue_tasks(session), await waiting_drafts(session)
    activity = activity_row(member, reach, items, window, meetings, overdue, drafts)
    if workspace.current() == workspace.SALES:  # S-1.9: the two meeting columns; Partnerships keeps its own
        activity.outreach = outreach_meetings.counts(await outreach_meetings.load(session, window, facts, stages), window, me, role)
    live = await drill.live_accounts(session)
    # The people tiles count the people the Prospects page can list: those at accounts that still exist.
    reached, responded = drill.people_ids(reach, me, "reached", live), drill.people_ids(reach, me, "responded", live)
    activity.reached, activity.responded = len(reached), len(responded)
    # The lines under Responded are lists of the same people, so they are counted from the same set.
    activity.positive, activity.negative = len(drill.outcome_of(reach, responded, "people_positive")), len(drill.outcome_of(reach, responded, "people_negative"))

    credit = [(me, role)]
    counted = await funnel_view._account_counts(session, window, [me], set())
    rows = funnel_view.build_steps(counted=counted, sourced=None, reach=reach, reps=[me], items=items, window=window, credit=credit, now={}, live=live)
    # An AE's page starts where their work starts; being given to an SDR isn't it.
    rows = [row for row in rows if row.key != "new_accounts" and not (ae and row.key == "assigned")]

    held = [row for row in await accounts_view.rows_of(session, stages, set()) if row["ae" if ae else "sdr"] == me]
    people = [row for row in await prospecting_view.rows_of(session, set()) if (row.assigned_to_id if ae else row.sdr_id) == me]
    # Review belongs to the person's SDR, so an AE only sees the ones they act as SDR on.
    review = sum(row.prospect_status == "pending_review" for row in await prospecting_view.rows_of(session, set()) if row.sdr_id == me)
    my_deals = [fact for fact in facts if (fact.owner_id if ae else fact.sdr_id) == me and fact.stage != WON]
    no_amount = sum(not fact.value for fact in my_deals if fact.stage in stages.open) if ae else 0
    counts = Counter(no_people=sum(row["no_people"] for row in held), quiet=sum(row["quiet"] for row in held))
    waiting = [
        Waiting(key="drafts", text=f"{many(drafts[me], 'campaign draft')} to approve", count=drafts[me], to="/review"),
        Waiting(key="overdue", text=many(overdue[me], "overdue task"), count=overdue[me], to="/my-day"),
        Waiting(key="people", text=f"{review:,} people waiting for your review", count=review, to="/prospects"),
        Waiting(key="no_amount", text=f"{many(no_amount, 'open deal')} with no amount", count=no_amount, to="/deals"),
        Waiting(key="no_people", text=f"{many(counts['no_people'], 'account')} with nobody on them", count=counts["no_people"], to="/accounts"),
        Waiting(key="quiet", text=f"{many(counts['quiet'], 'account')} with no touch in 30 days", count=counts["quiet"], to="/accounts"),
    ]  # fmt: skip

    quarter = None
    if ae:
        report = await attainment.report(session, 0, only={me})
        row = report.rows[0] if report.rows else None
        if row:
            quarter = MyAttainment(quota=row.quota, closed=row.closed, attainment=row.attainment, pipeline=row.pipeline, pipeline_goal=row.pipeline_goal, coverage=row.coverage)
    targets = await weekly_targets(session)
    return MineAnswer(
        role=role, steps=rows, activity=activity, accounts=len(held), accounts_parked=sum(row["parked"] for row in held), accounts_with_deal=sum(row["open_deal"] for row in held),
        people=len(people), people_mailable=sum(bool(row.email) and not row.do_not_contact for row in people), people_verified=sum(row.email_status == "valid" for row in people),
        people_phone=sum(bool(row.phone) for row in people), waiting=[item for item in waiting if item.count], deals=[row for row in stage_rows(my_deals, stages, await momentum_of(session)) if row.deals],
        attainment=quarter, targets=targets["ae" if ae else "sdr"],
    )  # fmt: skip
