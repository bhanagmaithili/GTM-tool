"""The pickup rule (owner decisions, 2026-10-27): a new lead's rep reaches out within their working hours.

Picked up means the assigned rep's own call (any outcome), email, LinkedIn or WhatsApp message to
someone at the account since the assignment; notes and status changes don't count. The rep has
``pickup_hours`` of their working time, then gets a reminder; ``escalate_hours`` of working time
after that, the approvers (Annie) are told. It runs on the classic assignment rows
(``marketing_assignment_reminders``), so a lead added by hand gets the same clock as one from the
inbox. ``plan`` decides; the classic reminder job sends, and only once the sales head switches the
rule on (``pickup_rule_on``). Until then the classic 24-hour reminder stands. On a shared
account (a regular account with marketing prospects) the clock follows its marketing AE and
SDR, and only its marketing prospects count, as the classic reminder does.
"""
from __future__ import annotations

import html
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import DateTime, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.marketing import MARKETING, in_marketing, is_shared, marketing_owner_id
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.intake import routing
from gtm.modules.intake.hours import Schedule, add_working_hours
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.identity import UserRecord
from gtm.platform import workspace

OUTREACH = ("call", "email", "linkedin", "whatsapp")
LOOKBACK = timedelta(days=30)

_reminders = table(
    "marketing_assignment_reminders", column("id", UUID), column("company_id", UUID), column("user_id", UUID), column("role", String),
    column("assigned_at", DateTime), column("status", String), column("rep_reminded_at", DateTime),
)  # fmt: skip
_activities = table(
    "activities", column("contact_id", UUID), column("deal_id", UUID), column("type", String), column("medium", String),
    column("created_by_id", UUID), column("email_from", String), column("created_at", DateTime),
)  # fmt: skip
_deals = workspace.table("deals", column("id", UUID), column("company_id", UUID), column("deleted_at", DateTime))


@dataclass(frozen=True)
class Rules:
    pickup_hours: float
    escalate_hours: float
    approver_ids: tuple[uuid.UUID, ...]
    default: Schedule
    schedules: dict[uuid.UUID, Schedule] = field(default_factory=dict)

    def schedule(self, user_id: uuid.UUID) -> Schedule:
        return self.schedules.get(user_id, self.default)

    def due(self, assigned_at: datetime, user_id: uuid.UUID) -> datetime:
        return add_working_hours(assigned_at, self.pickup_hours, self.schedule(user_id))

    def escalate_at(self, assigned_at: datetime, user_id: uuid.UUID) -> datetime:
        return add_working_hours(self.due(assigned_at, user_id), self.escalate_hours, self.schedule(user_id))


async def rules(session: AsyncSession) -> Rules | None:
    """The rule as the sales head set it, or None while the classic 24-hour reminder still applies."""
    _, settings = await routing.load(session)
    if not settings.pickup_rule_on:
        return None
    default = Schedule.parse(settings.default_hours.model_dump())
    schedules = {m.user_id: Schedule.parse(m.hours.model_dump(), default) for m in settings.members if m.hours}
    return Rules(pickup_hours=settings.pickup_hours, escalate_hours=settings.escalate_hours, approver_ids=tuple(settings.approver_ids),
                 default=default, schedules=schedules)  # fmt: skip


async def reached_out(session: AsyncSession, *, rep_id: uuid.UUID, rep_email: str | None, account_id: uuid.UUID, since: datetime,
                      marketing_people_only: bool = False) -> bool:  # fmt: skip
    """The rep's own call, email, LinkedIn or WhatsApp message to the account's people or on its deals, since ``since``."""
    a = _activities
    people = select(ProspectRecord.id).where(ProspectRecord.company_id == account_id)
    if marketing_people_only:
        people = people.where(ProspectRecord.lead_origin == MARKETING)
    deals = select(_deals.c.id).where(_deals.c.company_id == account_id, _deals.c.deleted_at.is_(None))
    by_rep = a.c.created_by_id == rep_id
    if rep_email:
        by_rep = or_(by_rep, func.lower(a.c.email_from).contains(rep_email.lower(), autoescape=True))
    found = await session.scalar(
        select(a.c.created_at).where(
            or_(a.c.contact_id.in_(people), a.c.deal_id.in_(deals)), or_(a.c.type.in_(OUTREACH), a.c.medium.in_(OUTREACH)), by_rep, a.c.created_at >= since,
        ).limit(1)
    )  # fmt: skip
    return found is not None


@dataclass
class Action:
    """What the reminder job should do with one assignment row."""

    row_id: uuid.UUID
    kind: str  # cancel | remind_rep | alert_approvers
    reason: str | None = None
    account_id: uuid.UUID | None = None
    account: str | None = None
    rep_id: uuid.UUID | None = None
    rep: str | None = None
    rep_email: str | None = None
    role: str | None = None
    assigned_at: datetime | None = None
    recipients: list[tuple[uuid.UUID, str, str]] = field(default_factory=list)  # (user id, email, name)


async def plan(session: AsyncSession, rule: Rules, now: datetime) -> list[Action]:
    """Every pending assignment from the last 30 days: cancel it, remind its rep, alert the approvers, or wait."""
    r = _reminders
    rows = (await session.execute(
        select(r).where(r.c.status == "pending", r.c.assigned_at >= now - LOOKBACK).order_by(r.c.assigned_at)
    )).all()  # fmt: skip
    if not rows:
        return []
    newest = {(company, role): at for company, role, at in (await session.execute(
        select(r.c.company_id, r.c.role, func.max(r.c.assigned_at)).where(r.c.company_id.in_({row.company_id for row in rows})).group_by(r.c.company_id, r.c.role)
    )).all()}  # fmt: skip
    approvers = [(u.id, u.email, u.name or u.email) for u in (await session.scalars(
        select(UserRecord).where(UserRecord.id.in_(rule.approver_ids), UserRecord.is_active.is_(True))
    )).all()] if rule.approver_ids else []  # fmt: skip
    actions: list[Action] = []
    for row in rows:
        account = await session.get(AccountRecord, row.company_id)
        rep = await session.get(UserRecord, row.user_id)
        if account is None or rep is None or account.deleted_at is not None:
            actions.append(Action(row.id, "cancel", "missing"))
            continue
        if row.assigned_at < newest.get((row.company_id, row.role), row.assigned_at):
            actions.append(Action(row.id, "cancel", "superseded"))
            continue
        if not in_marketing(account):
            actions.append(Action(row.id, "cancel", "not_marketing"))
            continue
        if marketing_owner_id(account, "ae" if row.role == "ae" else "sdr") != row.user_id:
            actions.append(Action(row.id, "cancel", "reassigned"))
            continue
        if account.account_status in INACTIVE_STATUSES:
            actions.append(Action(row.id, "cancel", "parked"))
            continue
        if await reached_out(session, rep_id=rep.id, rep_email=rep.email, account_id=account.id, since=row.assigned_at, marketing_people_only=is_shared(account)):
            actions.append(Action(row.id, "cancel", "picked_up"))
            continue
        base = dict(account_id=account.id, account=account.name, rep_id=rep.id, rep=rep.name or rep.email, rep_email=rep.email, role=row.role,
                    assigned_at=row.assigned_at)  # fmt: skip
        if row.rep_reminded_at is None and now >= rule.due(row.assigned_at, rep.id):
            actions.append(Action(row.id, "remind_rep", **base, recipients=[(rep.id, rep.email, rep.name or rep.email)]))
        elif row.rep_reminded_at is not None and now >= rule.escalate_at(row.assigned_at, rep.id):
            actions.append(Action(row.id, "alert_approvers", **base, recipients=approvers))
    return actions


def _hours(value: float) -> str:
    return f"{value:g} working hour{'' if value == 1 else 's'}"


def message(action: Action, rule: Rules, url: str) -> tuple[str, str, str]:
    """(subject, plain, html) for a reminder to the rep or an alert to the approvers."""
    account, rep = action.account or "An account", action.rep or "The rep"
    if action.kind == "remind_rep":
        subject = f"Reach out to {account}: it's been {_hours(rule.pickup_hours)}"
        lines = [f"{account} was assigned to you and nobody has heard from you yet.",
                 "Picked up means your first call, email, LinkedIn or WhatsApp message to them.",
                 f"If there's still nothing in {_hours(rule.escalate_hours)}, your manager is told."]  # fmt: skip
    else:
        subject = f"{rep} hasn't reached out to {account} yet"
        lines = [f"{account} was assigned to {rep} and there's still no call, email, LinkedIn or WhatsApp message from them.",
                 f"{rep} was reminded {_hours(rule.escalate_hours)} ago. Reassign it, or check in with them."]  # fmt: skip
    plain = "\n\n".join([*lines, f"Open the account: {url}"])
    body = "".join(f"<p style=\"margin:0 0 12px\">{html.escape(line)}</p>" for line in lines)
    page = (f"<div style=\"font-family:Arial,sans-serif;font-size:14px;color:#1f2933;max-width:560px\">{body}"
            f"<p style=\"margin:16px 0 0\"><a href=\"{html.escape(url, quote=True)}\" style=\"color:#1f6feb\">Open {html.escape(account)}</a></p></div>")  # fmt: skip
    return subject, plain, page
