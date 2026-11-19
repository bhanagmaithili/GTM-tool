"""What each rule finds right now. Every check is safe to run again: an alert's dedup key says it only once."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, DateTime, String, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stages as deal_stages
from gtm.modules.intake import routing as intake_routing
from gtm.modules.intake.models import InboundLeadRecord
from gtm.modules.plan import rules as plan_rules
from gtm.modules.plan import service as plan_service
from gtm.modules.plan.calendar import month_of
from gtm.modules.meetings.work import hidden_ids
from gtm.modules.plan.first_meetings import Context
from gtm.modules.plan.first_meetings import load as load_first_meetings
from gtm.modules.plan.schemas import FirstMeeting, Scorecard
from gtm.modules.alerts import trends
from gtm.modules.events.logistics_alerts import goodies_shortfall
from gtm.modules.events.accounts_alerts import event_accounts_unowned
from gtm.modules.events.accounts_review_alert import event_accounts_review
from gtm.modules.events.during_alert import event_hot_lead
from gtm.modules.alerts.schemas import Alert, AlertTask
from gtm.platform.identity import UserRecord
from gtm.platform import workspace

_deals = workspace.table(
    "deals", column("id", UUID), column("name", String), column("stage", String), column("assigned_to_id", UUID), column("company_id", UUID),
    column("stage_entered_at", DateTime), column("created_at", DateTime), column("next_step_updated_at", DateTime), column("deleted_at", DateTime),
)  # fmt: skip
_companies = table("companies", column("id", UUID), column("assigned_to_id", UUID))
_meetings = table(
    "meetings", column("id", UUID), column("title", String), column("scheduled_at", DateTime), column("status", String), column("is_internal", Boolean),
    column("deal_id", UUID), column("company_id", UUID),
)  # fmt: skip
_history = table("deal_stage_history", column("deal_id", UUID), column("changed_at", DateTime))


@dataclass
class Run:
    session: AsyncSession
    ctx: Context
    since: datetime
    now: datetime  # aware UTC
    active: set[uuid.UUID]
    _cards: list[Scorecard] | None = None
    _meetings: list[FirstMeeting] | None = field(default=None)

    @property
    def naive_now(self) -> datetime:
        return self.now.replace(tzinfo=None)

    @property
    def local(self) -> datetime:
        return self.now.astimezone(self.ctx.tz)

    async def cards(self) -> list[Scorecard]:
        if self._cards is None:
            self._cards = (await plan_service.team(self.session)).cards
        return self._cards

    async def first_meetings(self) -> list[FirstMeeting]:
        if self._meetings is None:
            self._meetings = await load_first_meetings(self.session, self.ctx, self.since)
        return self._meetings


def _ids(values: Any) -> list[uuid.UUID]:
    out = []
    for v in values or []:
        try:
            out.append(uuid.UUID(str(v)))
        except ValueError:
            continue
    return out


def _to(run: Run, people: list[uuid.UUID | None]) -> list[uuid.UUID]:
    return [p for p in dict.fromkeys(people) if p and p in run.active]


LEAD_LOOKBACK = timedelta(days=7)  # switching the rule on doesn't tell about an old backlog; the lead inbox lists it
LEAD_INBOX = "/marketing-inbound"  # the lead inbox itself (opens on Pending); /marketing-inbound/inbox is only a redirect to it


def _waited(since: datetime, now: datetime) -> str:
    hours = int((now - since).total_seconds() // 3600)
    return "under an hour" if hours < 1 else f"{hours} hour{'' if hours == 1 else 's'}" if hours < 48 else f"{hours // 24} days"


async def lead_waiting(run: Run, s: dict[str, Any]) -> list[Alert]:
    # Leads from senders only: whoever imported a list is an approver and knows it's there.
    lead = InboundLeadRecord
    after = timedelta(hours=float(s["after_hours"]))
    rows = (await run.session.scalars(
        select(lead).where(lead.status == "pending", lead.is_test.is_(False), lead.source == "api", lead.received_at <= run.now - after,
                           lead.received_at > run.now - after - LEAD_LOOKBACK).order_by(lead.received_at).limit(200)
    )).all()  # fmt: skip
    if not rows:
        return []
    who = _to(run, [*await intake_routing.approvers_to_tell(run.session), *_ids(s["notify"])])
    out = []
    for row in rows:
        person = " ".join(p for p in (row.first_name, row.last_name) if p) or row.email or "Someone"
        company = row.company_name or row.domain
        name = f"{person} ({company})" if company else person
        came = f"It came in {_waited(row.received_at, run.now)} ago{f' from {row.form}' if row.form else ''}."
        body = f"{came} Accept or reject it in the lead inbox so it reaches its rep."
        out += [Alert(user, "lead_waiting", f"Lead waiting: {name}", body, f"alert:lead_waiting:{row.id}", {"url": LEAD_INBOX}) for user in who]
    return out


async def approval_waiting(run: Run, s: dict[str, Any]) -> list[Alert]:
    from gtm.modules.events import approvals
    from gtm.modules.events.models import EventApprovalRecord, EventRecord

    after = timedelta(hours=float(s["after_hours"]))
    rows = (await run.session.execute(
        select(EventApprovalRecord, EventRecord.name).join(EventRecord, EventRecord.id == EventApprovalRecord.event_id)
        .where(EventApprovalRecord.status == approvals.WAITING, EventApprovalRecord.created_at <= run.naive_now - after).order_by(EventApprovalRecord.created_at).limit(200)
    )).all()  # fmt: skip
    out = []
    for row, event_name in rows:
        what = f"{row.kind} approval" + (f" for {row.description}" if row.description else "")
        who = _to(run, [*await approvals.current_approvers(run.session, row), *_ids(s["notify"])])
        out += [Alert(user, "approval_waiting", f"Approval waiting: {event_name}", f"A {what} is waiting for an answer.", f"alert:approval_waiting:{row.id}:{row.step}",
                      {"url": f"/approvals/{row.id}", "event_id": str(row.event_id)}) for user in who]  # fmt: skip
    return out


async def checklist_overdue(run: Run, s: dict[str, Any]) -> list[Alert]:
    from gtm.modules.events import checklist
    from gtm.modules.events import vocabulary as ev
    from gtm.modules.events.models import EventChecklistItemHistoryRecord, EventChecklistItemRecord, EventRecord

    today = run.naive_now.date()
    rows = (await run.session.execute(
        select(EventChecklistItemRecord, EventRecord.name).join(EventRecord, EventRecord.id == EventChecklistItemRecord.event_id)
        .where(EventChecklistItemRecord.due_date.is_not(None), EventChecklistItemRecord.due_date < today, EventChecklistItemRecord.status.not_in(tuple(ev.CLOSED_ITEM)), EventRecord.status != "Done")
        .order_by(EventChecklistItemRecord.due_date).limit(500)
    )).all()  # fmt: skip
    ladders = {
        "marketing": [("owner", int(s["owner_after_days"]), None), ("first", int(s["first_after_days"]), _ids(s["first_notify"])), ("last", int(s["last_after_days"]), _ids(s["last_notify"]))],
        "sales": [("owner", int(s["owner_after_days"]), None), ("first", int(s["first_after_days"]), _ids(s["sales_first_notify"])), ("last", int(s["last_after_days"]), _ids(s["sales_last_notify"]))],
    }
    out = []
    for item, event_name in rows:
        late = (today - item.due_date).days
        ladder = ladders.get(item.owner_kind) or ladders["marketing"]
        for rung, days, people in ladder:
            if late < days:
                continue
            to = _to(run, [item.owner_id] if rung == "owner" else people or [])
            body = f"\"{item.label}\" was due {item.due_date:%d %b} ({late} day{'' if late == 1 else 's'} ago)."
            out += [Alert(user, "checklist_overdue", f"Event item overdue: {event_name}", body, f"alert:checklist_overdue:{item.id}:{rung}", {"url": f"/events/{item.event_id}"}) for user in to]
            if to:
                ref = f"alert:checklist_overdue:{item.id}:{rung}"
                if not await run.session.scalar(select(EventChecklistItemHistoryRecord.id).where(EventChecklistItemHistoryRecord.ref == ref).limit(1)):
                    checklist.log(run.session, item, "nudge" if rung == "owner" else "escalation", run.naive_now, to=rung, comment=f"{late} day{'' if late == 1 else 's'} overdue", source="alert", ref=ref)
    return out


async def first_meeting_unmarked(run: Run, s: dict[str, Any]) -> list[Alert]:
    out = []
    after = timedelta(hours=float(s["remind_after_hours"]))
    # Only meetings since the plan began, as My day lists them: earlier ones never earned points, so there's nothing to mark.
    floor = await plan_rules.first_effective(run.session)
    for m in await run.first_meetings():
        if m.status != "waiting" or (floor is not None and m.at.date() < floor):
            continue
        payload = {"meeting_id": str(m.meeting_id)}
        what = f"Your first meeting with {m.account.name} on {m.at:%d %b}: qualified, not qualified, or a no-show?"
        if m.ae and run.naive_now >= m.at.replace(tzinfo=None) + after:
            out += [Alert(user, "first_meeting_unmarked", f"Mark the first meeting with {m.account.name}", f"{what} It's due {m.due:%d %b}.",
                          f"alert:first_meeting:{m.meeting_id}:ae", payload) for user in _to(run, [m.ae.id])]  # fmt: skip
        if run.ctx.today > m.due:
            late = f"{m.ae.name if m.ae else 'The AE'} hasn't marked the {m.at:%d %b} first meeting with {m.account.name}. After {m.cutoff:%d %b} it earns nothing."
            out += [Alert(user, "first_meeting_unmarked", f"First meeting with {m.account.name} not marked", late, f"alert:first_meeting:{m.meeting_id}:late", payload)
                    for user in _to(run, [*_ids(s["escalate_to"]), m.sdr.id if m.sdr else None]) if not m.ae or user != m.ae.id]  # fmt: skip
    return out


async def meeting_follow_up_missing(run: Run, s: dict[str, Any]) -> list[Alert]:
    m, d, c, h = _meetings, _deals, _companies, _history
    latest = run.naive_now - timedelta(hours=float(s["after_hours"]))
    moved = select(func.max(h.c.changed_at)).where(h.c.deal_id == d.c.id).scalar_subquery()
    rows = (await run.session.execute(
        select(m.c.id, m.c.scheduled_at, d.c.id.label("deal_id"), d.c.name, func.coalesce(d.c.assigned_to_id, c.c.assigned_to_id).label("ae"),
               d.c.next_step_updated_at, moved.label("moved"))
        .select_from(m.join(d, d.c.id == m.c.deal_id).outerjoin(c, c.c.id == d.c.company_id))
        .where(m.c.status == "completed", func.coalesce(m.c.is_internal, False).is_(False), m.c.id.not_in(hidden_ids()), d.c.deleted_at.is_(None),
               m.c.scheduled_at <= latest, m.c.scheduled_at >= run.naive_now - timedelta(days=7))
    )).all()  # fmt: skip
    out = []
    for r in rows:
        touched = max((t for t in (r.next_step_updated_at, r.moved) if t), default=None)
        if touched and touched >= r.scheduled_at:
            continue
        body = f"The {r.scheduled_at:%d %b} meeting isn't written up on {r.name}: notes, MEDDPICC, stage, close date and next step."
        out += [Alert(user, "meeting_follow_up_missing", f"Update {r.name} after the meeting", body, f"alert:follow_up:{r.id}", {"deal_id": str(r.deal_id)})
                for user in _to(run, [r.ae])]  # fmt: skip
    return out


async def deal_review_due(run: Run, s: dict[str, Any]) -> list[Alert]:
    # Opportunities, as the comp plan means it: the plan's qualified stages, not prospecting ones, after the plan's "Deal review after".
    pipeline = await deal_stages.load(run.session)
    open_stages = [stage.id for stage in pipeline.stages if stage.group != "closed" and stage.id in run.ctx.settings.qualified_stages]
    d = _deals
    since = func.coalesce(d.c.stage_entered_at, d.c.created_at)
    after = timedelta(days=run.ctx.settings.stall_days)
    rows = (await run.session.execute(
        select(d.c.id, d.c.name, d.c.stage, d.c.assigned_to_id, since.label("since"))
        .where(d.c.deleted_at.is_(None), d.c.stage.in_(open_stages), since <= run.naive_now - after,
               since > run.naive_now - after - timedelta(days=float(s["catch_up_days"])))
    )).all()  # fmt: skip
    labels = {stage.id: stage.label for stage in pipeline.stages}
    reviewers = _ids(s["reviewers"])
    out = []
    for r in rows:
        days = (run.naive_now - r.since).days
        key = f"alert:deal_review:{r.id}:{r.stage}:{r.since:%Y%m%d}"
        body = f"{r.name} has been in {labels.get(r.stage, r.stage)} for {days} days with no stage progress. Review it with the AE."
        payload = {"deal_id": str(r.id)}
        task = AlertTask("deal", r.id, f"Deal review: {r.name}", f"No stage progress for {days} days. Agree the next move with the AE, or close it out.")
        out += [Alert(user, "deal_review_due", f"Deal review: {r.name}", body, key, payload, task=task if user != r.assigned_to_id else None)
                for user in _to(run, [r.assigned_to_id, *reviewers])]  # fmt: skip
    return out


def _week(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


async def pipeline_coverage_low(run: Run, s: dict[str, Any]) -> list[Alert]:
    if run.local.weekday() != int(s["weekday"]) or run.local.hour < 9:
        return []
    out = []
    for card in await run.cards():
        coverage = next((m for m in (card.ae.pipeline if card.ae else []) if m.key == "coverage"), None)
        if not coverage or not coverage.tracked or coverage.percent is None or coverage.percent >= 100:
            continue
        body = f"Qualified pipeline is {coverage.value:.1f}× {coverage.label.split('vs ')[-1]}; the plan asks for {coverage.target:.0f}×."
        for user in _to(run, [card.person.id, *_ids(s["notify"])]):
            whose = "Your" if user == card.person.id else f"{card.person.name}'s"
            out.append(Alert(user, "pipeline_coverage_low", f"{whose} pipeline is thin", body, f"alert:coverage:{card.person.id}:{_week(run.local.date())}",
                             {"url": f"/plan/people/{card.person.id}"}))  # fmt: skip
    return out


async def sdr_behind_pace(run: Run, s: dict[str, Any]) -> list[Alert]:
    if run.local.day < int(s["from_day"]) or run.local.weekday() >= 5:
        return []
    out = []
    for card in await run.cards():
        sdr = card.sdr
        if not sdr or sdr.points >= sdr.expected_by_now * float(s["pace_line"]) / 100:
            continue
        body = f"{sdr.points} of {sdr.quota} points so far in {sdr.month_label}; on pace would be about {round(sdr.expected_by_now)}."
        out += [Alert(user, "sdr_behind_pace", "Behind pace on points" if user == card.person.id else f"{card.person.name} is behind pace", body,
                      f"alert:pace:{card.person.id}:{_week(run.local.date())}", {"url": f"/plan/people/{card.person.id}"})
                for user in _to(run, [card.person.id, *_ids(s["notify"])])]  # fmt: skip
    return out


async def plan_milestone(run: Run, s: dict[str, Any]) -> list[Alert]:
    out = []
    month = month_of(run.ctx.today)
    for card in await run.cards():
        who = [card.person.id, *_ids(s["notify"])]
        if card.sdr and card.sdr.band and card.sdr.band >= 70:
            line = card.sdr.band
            out += [Alert(user, "plan_milestone", f"{'You' if user == card.person.id else card.person.name} passed {line}% of {card.sdr.month_label}'s points",
                          f"{card.sdr.points} of {card.sdr.quota} points.", f"alert:milestone:{card.person.id}:{month.start:%Y-%m}:{line}",
                          {"url": f"/plan/people/{card.person.id}"}) for user in _to(run, who)]  # fmt: skip
        if card.ae and card.ae.gate:
            line = card.ae.gate
            out += [Alert(user, "plan_milestone", f"{'You' if user == card.person.id else card.person.name} passed {line}% of the {card.ae.year_label} quota",
                          f"${card.ae.year_booked:,.0f} of ${card.ae.year_quota:,.0f} first-year ACV.", f"alert:milestone:{card.person.id}:{card.ae.year_label}:{line}",
                          {"url": f"/plan/people/{card.person.id}"}) for user in _to(run, who)]  # fmt: skip
    return out


async def plan_watch(run: Run, s: dict[str, Any]) -> list[Alert]:
    if run.local.day > 7:
        return []
    notify = _to(run, _ids(s["notify"]))
    if not notify:
        return []
    months = max(int(s["quota_months"]), int(s["activity_months"]))
    ends, cursor = [], run.ctx.today.replace(day=1)
    for _ in range(months):
        cursor -= timedelta(days=1)
        ends.append(cursor)
        cursor = cursor.replace(day=1)
    people = list((await plan_rules.measured(run.session)).values())
    history = [await plan_service.scorecards(run.session, people, end) for end in ends]
    out = []
    for card in await run.cards():
        if not card.sdr:
            continue
        past = [next((c.sdr for c in cards if c.person.id == card.person.id and c.sdr), None) for cards, _, _ in history]
        under_quota = all(p and p.points < p.quota for p in past[: int(s["quota_months"])])
        under_gate = all(p and not p.gate_met for p in past[: int(s["activity_months"])])
        if not (under_quota or under_gate):
            continue
        why = f"under the points quota {s['quota_months']} months running" if under_quota else f"under the activity gate {s['activity_months']} months running"
        out += [Alert(user, "plan_watch", f"{card.person.name}: plan review", f"{card.person.name} has been {why}. The comp plan calls for a review with the Head of Sales.",
                      f"alert:watch:{card.person.id}:{run.ctx.today:%Y-%m}", {"url": f"/plan/people/{card.person.id}"}) for user in notify]  # fmt: skip
    return out


async def team_activity_drop(run: Run, s: dict[str, Any]) -> list[Alert]:
    if run.local.weekday() != int(s["weekday"]) or run.local.hour < 9:
        return []
    notify = _to(run, _ids(s["notify"]))
    lines = await trends.team_activity(run.session, run.local, run.ctx.tz, float(s["drop_percent"])) if notify else []
    if not lines:
        return []
    body = ". ".join(lines) + ". Sales Analytics has it by rep."
    return [Alert(user, "team_activity_drop", "The team's activity is falling", body, f"alert:team_activity:{_week(run.local.date())}",
                  {"url": "/sales-analytics"}) for user in notify]  # fmt: skip


CHECKS = {
    "event_accounts_unowned": event_accounts_unowned,
    "event_accounts_review": event_accounts_review,
    "event_hot_lead": event_hot_lead,
    "lead_waiting": lead_waiting,
    "approval_waiting": approval_waiting,
    "checklist_overdue": checklist_overdue,
    "first_meeting_unmarked": first_meeting_unmarked,
    "meeting_follow_up_missing": meeting_follow_up_missing,
    "deal_review_due": deal_review_due,
    "pipeline_coverage_low": pipeline_coverage_low,
    "sdr_behind_pace": sdr_behind_pace,
    "plan_milestone": plan_milestone,
    "plan_watch": plan_watch,
    "team_activity_drop": team_activity_drop,
    "goodies_shortfall": goodies_shortfall,
}


async def run_checks(session: AsyncSession, enabled: list, now: datetime | None = None) -> list[Alert]:
    ctx, since = await plan_service.context(session)
    active = set((await session.scalars(select(UserRecord.id).where(UserRecord.is_active.is_(True)))).all())
    run = Run(session=session, ctx=ctx, since=since, now=now or datetime.now(UTC), active=active)
    out: list[Alert] = []
    for rule, settings in enabled:
        out += await CHECKS[rule.key](run, settings)
    return out
