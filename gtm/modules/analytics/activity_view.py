"""What each SDR and AE did and what came back, then the campaigns. Everyone on the plan has a row, even at zero."""
from __future__ import annotations

import uuid
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import drill, meeting_counts, reach as reach_rules
from gtm.modules.analytics import milestones as steps
from gtm.modules.analytics import roster as team
from gtm.modules.analytics import campaign_extras, outreach_meetings
from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.journey_schemas import ActivityAnswer, Campaigns, NoRep, RepActivity, TeamLine, WeeklyTargets
from gtm.modules.analytics.journey_tables import drafts, enrollments, tasks
from gtm.modules.analytics.reach import Reach
from gtm.modules.analytics.vocabulary import Stages
from gtm.modules.analytics.window import Window
from gtm.modules.reports import activity_report
from gtm.modules.reports import settings as report_settings
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive

METRICS = ("emails_sent", "calls_connected", "demos_booked", "demos_done")
BY_HAND = ("whatsapp", "imessage", "video_pitch")


async def weekly_targets(session: AsyncSession) -> dict[str, WeeklyTargets]:
    targets = await report_settings.targets(session)
    return {role: WeeklyTargets(**{metric: targets.weekly_target(None, role, metric) for metric in METRICS}) for role in ("sdr", "ae")}


async def overdue_tasks(session: AsyncSession) -> Counter[uuid.UUID]:
    rows = await session.execute(select(tasks.c.assigned_to_id, func.count()).where(tasks.c.status == "open", tasks.c.due_at < utc_now_naive()).group_by(tasks.c.assigned_to_id))
    return Counter(dict(rows.all()))


async def waiting_drafts(session: AsyncSession) -> Counter[uuid.UUID]:
    rows = await session.execute(
        select(enrollments.c.sender_id, func.count()).select_from(drafts.join(enrollments, enrollments.c.id == drafts.c.enrollment_id))
        .where(drafts.c.status == "draft").group_by(enrollments.c.sender_id)
    )  # fmt: skip
    return Counter(dict(rows.all()))


def activity_row(member: team.Member, reach: Reach, items: list[steps.Milestone], window: Window, meetings: Counter, overdue: Counter, waiting: Counter, by_hand: Counter | None = None) -> RepActivity:
    work = reach.by_rep.get(member.id) or reach_rules.Work()
    one = [(member.id, member.role)]
    return RepActivity(
        id=member.id, name=member.name, role=member.role, accounts_touched=len(work.touched), reached=len(work.reached), responded=len(work.responded), email_replies=len(work.email_replied), positive=reach.positive(work.responded),
        negative=reach.negative(work.responded), other=reach.tone_count(work.responded, "other"), calls=work.calls, connected=work.connected, emails=work.emails, linkedin=work.linkedin, linkedin_connects=work.connects, linkedin_messages=work.messages, accepted=work.accepted,
        linkedin_replies=len(work.linkedin_replied), linkedin_positive=reach.positive(work.linkedin_replied, "linkedin"), linkedin_negative=reach.negative(work.linkedin_replied, "linkedin"), responded_calls=len(work.called), call_positive=len(work.called_positive), call_negative=len(work.called_negative),
        email_bounced=work.bounced, email_positive=reach.positive(work.email_replied, "email"), email_negative=reach.negative(work.email_replied, "email"),
        # Sent by the rep by hand and taken on their word (Rakesh, 14 Nov): shown on their own, never added into calls, emails or LinkedIn, and with no target.
        voicemails=work.voicemails, **{kind: (by_hand or Counter())[(member.id, kind)] for kind in BY_HAND},
        meetings=meetings[member.id], new_meetings=steps.new_for(items, "meeting", window, member.id, member.role), booked=steps.count(items, "meeting", window, one), demos=steps.count(items, "demo_done", window, one),
        qualified=steps.count(items, "qualified", window, one), overdue=overdue[member.id], drafts=waiting[member.id],
    )  # fmt: skip


async def team_line(session: AsyncSession, reach: Reach, meetings: int) -> TeamLine:
    """The whole team's numbers by the same rules as a row: sums of the reps' counts, and the people each reached or answered, once. The lists behind them are ``drill.events(me=None)`` and ``drill.team_people``."""
    total = drill.team_work(reach)
    live = await drill.live_accounts(session)
    reached, responded = drill.team_people(reach, "reached", live), drill.team_people(reach, "responded", live)
    return TeamLine(
        accounts_touched=len(total.touched), reached=len(reached), calls=total.calls, connected=total.connected, emails=total.emails, email_replies=len(total.email_replied), email_positive=reach.positive(total.email_replied, "email"), email_negative=reach.negative(total.email_replied, "email"),
        linkedin_connects=total.connects, accepted=total.accepted, linkedin_messages=total.messages, linkedin_replies=len(total.linkedin_replied), linkedin_positive=reach.positive(total.linkedin_replied, "linkedin"),
        linkedin_negative=reach.negative(total.linkedin_replied, "linkedin"), responded=len(responded), responded_positive=reach.positive(responded), responded_negative=reach.negative(responded), meetings=meetings,
    )  # fmt: skip


async def _strip(session: AsyncSession, reps: list[uuid.UUID]) -> Campaigns:
    found = await campaign_extras.strip(session, reps)
    return Campaigns(by_rep=found.drafts_by_rep, inboxes=found.inboxes, manual_linkedin=found.manual_linkedin)


async def activity_view(session: AsyncSession, facts: list[DealFact], window: Window, stages: Stages, *, reps: list[uuid.UUID], geographies: set[str]) -> ActivityAnswer:
    reach = await reach_rules.load(session, window.start, window.end, stages, geographies)
    roster = await team.load(session, reach, stages)
    items = await steps.milestones(session, facts)
    meetings = await meeting_counts.counts(session, window, facts, stages)
    first_meetings = await outreach_meetings.load(session, window, facts, stages) if workspace.current() == workspace.SALES else []  # Sales only: Partnerships keeps its own meeting rule
    overdue, waiting = await overdue_tasks(session), await waiting_drafts(session)
    by_hand = await activity_report.touches(session, window.start, window.end, BY_HAND)

    def rows(members: list[team.Member]) -> list[RepActivity]:
        chosen = [member for member in members if not reps or member.id in reps]
        made = [activity_row(member, reach, items, window, meetings, overdue, waiting, by_hand) for member in chosen]
        for row in made:
            row.outreach = outreach_meetings.counts(first_meetings, window, row.id, row.role)
        return sorted(made, key=lambda row: (-row.reached, row.name))

    gone = [work for rep, work in reach.by_rep.items() if rep is not None and rep in roster.inactive]
    nobody = reach.by_rep.get(None) or reach_rules.Work()
    targets = await weekly_targets(session)
    return ActivityAnswer(
        sdrs=rows([member for member in roster.plan if member.role == "sdr"]),
        aes=rows([member for member in roster.plan if member.role == "ae"]),
        others=rows(roster.others),
        no_rep=NoRep(emails=sum(work.emails for work in gone), calls=sum(work.calls for work in gone), linkedin=sum(work.linkedin for work in gone), meetings=meetings[None],
                      unassigned_calls=nobody.calls, unassigned_emails=nobody.emails, unassigned_linkedin=nobody.linkedin),
        sdr_targets=targets["sdr"], ae_targets=targets["ae"],
        campaign=await _strip(session, reps),
        team=None if geographies else await team_line(session, reach, len(outreach_meetings.team(first_meetings, window)) if workspace.current() == workspace.SALES else sum(meetings.values())),  # Sales: each first meeting from outreach once; Partnerships keeps its own count
    )  # fmt: skip
