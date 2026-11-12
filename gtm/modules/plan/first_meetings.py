"""First meetings: which held meetings the AE owes a qualified-or-not call on, and what each earns the SDR.

An account's first meeting is its earliest held client meeting since the plan began, skipping no-shows and
meetings the AE marked not qualified (the next one can still qualify). Once one qualifies, or its deal
reaches a POC without being marked, the account earns nothing again until ``reearn_months`` later. A
meeting nobody marks by the cutoff lapses and earns nothing, and the account's later meetings in that
window aren't first meetings either. Points go to the deal's SDR (else the account's), only for outbound
accounts; a marketing lead goes to the AE. The plan names all of this; the numbers come from its settings.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Boolean, DateTime, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.meetings.work import hidden_ids
from gtm.modules.plan.calendar import add_business_days, add_months
from gtm.modules.plan.models import QualificationRecord
from gtm.modules.plan.quotas import Quotas
from gtm.modules.plan.schemas import FirstMeeting, PlanRecord, PlanSettings, QualificationRead
from gtm.modules.mailboxes import privacy
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform import workspace

MEETINGS = table(
    "meetings", column("id", UUID), column("title", String), column("company_id", UUID), column("deal_id", UUID), column("scheduled_at", DateTime),
    column("status", String), column("meeting_type", String), column("is_internal", Boolean), column("owner_user_id", UUID),
    column("external_source", String), column("synced_by_user_id", UUID), column("workspace", String),
)  # fmt: skip
DEALS = workspace.table(
    "deals", column("id", UUID), column("name", String), column("company_id", UUID), column("stage", String), column("assigned_to_id", UUID),
    column("sdr_id", UUID), column("is_marketing_lead", Boolean), column("deleted_at", DateTime),
)  # fmt: skip
COMPANIES = table(
    "companies", column("id", UUID), column("name", String), column("assigned_to_id", UUID), column("sdr_id", UUID), column("motion", String), column("icp_motion", String),
    column("deleted_at", DateTime),
)  # fmt: skip
STAGE_HISTORY = table("deal_stage_history", column("deal_id", UUID), column("to_stage", String), column("changed_at", DateTime))

# Meeting kinds that are never a first meeting.
LATER_TYPES = ("poc", "qbr", "roi_review")
HELD, NO_SHOW = "completed", "no_show"


@dataclass(frozen=True)
class Context:
    settings: PlanSettings
    tz: ZoneInfo
    today: date
    quotas: Quotas = field(default_factory=Quotas)


def local_day(moment: datetime, tz: ZoneInfo) -> date:
    aware = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    return aware.astimezone(tz).date()


async def _rows(session: AsyncSession, since: datetime, until: datetime, account_id: uuid.UUID | None = None) -> list[Any]:
    m, d, c = MEETINGS, DEALS, COMPANIES
    account = func.coalesce(m.c.company_id, d.c.company_id)
    query = (
        select(m.c.id, m.c.title, m.c.scheduled_at, m.c.status, m.c.deal_id, m.c.owner_user_id, account.label("account_id"),
               c.c.name.label("account_name"), c.c.assigned_to_id.label("account_ae"), c.c.sdr_id.label("account_sdr"), c.c.motion,
               d.c.name.label("deal_name"), d.c.stage.label("deal_stage"), d.c.assigned_to_id.label("deal_ae"), d.c.sdr_id.label("deal_sdr"),
               d.c.is_marketing_lead)
        .select_from(m.outerjoin(d, (d.c.id == m.c.deal_id) & d.c.deleted_at.is_(None)).outerjoin(c, c.c.id == account))
        .where(workspace.mine(m.c.workspace), m.c.status.in_((HELD, NO_SHOW)), func.coalesce(m.c.is_internal, False).is_(False), m.c.id.not_in(hidden_ids()), ~privacy.unsynced_calendar(m), account.is_not(None), c.c.deleted_at.is_(None),
               or_(m.c.meeting_type.is_(None), m.c.meeting_type.not_in(LATER_TYPES)), m.c.scheduled_at >= since, m.c.scheduled_at < until)
        .order_by(m.c.scheduled_at)
    )  # fmt: skip
    if account_id is not None:
        query = query.where(account == account_id)
    return list((await session.execute(query)).all())


async def _converted(session: AsyncSession, accounts: set[uuid.UUID], stages: list[str]) -> dict[uuid.UUID, datetime | None]:
    """When each account's deals first reached a POC; None for a deal there now whose history doesn't say when."""
    if not accounts or not stages:
        return {}
    d, h = DEALS, STAGE_HISTORY
    hist = await session.execute(
        select(d.c.company_id, func.min(h.c.changed_at)).select_from(h.join(d, d.c.id == h.c.deal_id))
        .where(d.c.company_id.in_(accounts), h.c.to_stage.in_(stages), d.c.deleted_at.is_(None)).group_by(d.c.company_id))  # fmt: skip
    out: dict[uuid.UUID, datetime | None] = {acc: at for acc, at in hist}
    now_there = await session.execute(select(d.c.company_id).where(d.c.company_id.in_(accounts), d.c.stage.in_(stages), d.c.deleted_at.is_(None)))
    for (acc,) in now_there:
        out.setdefault(acc, None)
    return out


def _read(q: QualificationRecord, names: dict[uuid.UUID, str]) -> QualificationRead:
    return QualificationRead(outcome=q.outcome, motion=q.motion, checks={k: bool(v) for k, v in (q.checks or {}).items()}, note=q.note,  # type: ignore[arg-type]
                             decided_at=q.decided_at, decided_by=PersonRef(id=q.decided_by_id, name=names[q.decided_by_id]) if q.decided_by_id in names else None)  # fmt: skip


def _ref(user_id: uuid.UUID | None, names: dict[uuid.UUID, str]) -> PersonRef | None:
    return PersonRef(id=user_id, name=names[user_id]) if user_id in names else None


async def load(session: AsyncSession, ctx: Context, since: datetime, account_id: uuid.UUID | None = None) -> list[FirstMeeting]:
    """Every first meeting held from ``since`` (naive UTC) to now, oldest first, with its status for the plan."""
    rows = await _rows(session, since, datetime.now(UTC).replace(tzinfo=None) + timedelta(days=1), account_id)
    if not rows:
        return []
    decisions = {q.meeting_id: q for q in (await session.scalars(select(QualificationRecord).where(QualificationRecord.meeting_id.in_([r.id for r in rows])))).all()}
    converted = await _converted(session, {r.account_id for r in rows}, ctx.settings.converted_stages)
    people = {p for r in rows for p in (r.deal_ae, r.account_ae, r.owner_user_id, r.deal_sdr, r.account_sdr)} | {q.decided_by_id for q in decisions.values()}
    names = {u.id: u.name or u.email for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({p for p in people if p})))).all()}
    by_account: dict[uuid.UUID, list[Any]] = defaultdict(list)
    for row in rows:
        by_account[row.account_id].append(row)

    rules, out = ctx.settings, []
    for account_rows in by_account.values():
        blocked_until: datetime | None = None
        for r in account_rows:
            if blocked_until and r.scheduled_at < blocked_until:
                continue
            q = decisions.get(r.id)
            reached = converted.get(r.account_id, False)
            # Already a POC before this meeting: it's deal work, not a first meeting.
            if q is None and isinstance(reached, datetime) and reached < r.scheduled_at:
                continue
            day = local_day(r.scheduled_at, ctx.tz)
            due, cutoff = add_business_days(day, rules.qualify_within_days), add_business_days(day, rules.qualify_cutoff_days)
            if q is not None:
                status = q.outcome
            elif r.status == NO_SHOW:
                status = "no_show"
            elif reached is not False:
                status = "converted"
            else:
                status = "waiting" if ctx.today <= cutoff else "lapsed"
            motion = (q.motion if q and q.outcome == "qualified" else None) or r.motion
            inbound = bool(r.is_marketing_lead)
            earns = status in ("qualified", "converted")
            points = rules.points_for(motion) if earns else 0
            out.append(FirstMeeting(
                meeting_id=r.id, title=r.title or "Untitled meeting", at=r.scheduled_at, account=PlanRecord(id=r.account_id, name=r.account_name or "Account"),
                deal=PlanRecord(id=r.deal_id, name=r.deal_name or "Deal") if r.deal_id and r.deal_name else None,
                ae=_ref(r.deal_ae or r.account_ae or r.owner_user_id, names), sdr=_ref(r.deal_sdr or r.account_sdr, names), status=status,  # type: ignore[arg-type]
                motion=motion, points=points, counted=earns and not inbound and points is not None, inbound=inbound, due=due, cutoff=cutoff,
                qualification=_read(q, names) if q else None,
            ))  # fmt: skip
            if status in ("qualified", "converted", "lapsed"):
                blocked_until = add_months(r.scheduled_at, rules.sdr.reearn_months)
            elif status == "waiting":
                break
    out.sort(key=lambda f: f.at)
    return out


def in_month(meeting: FirstMeeting, start: date, end: date, tz: ZoneInfo) -> bool:
    """Points count in the month the meeting took place, not when it was booked or marked."""
    return start <= local_day(meeting.at, tz) <= end
