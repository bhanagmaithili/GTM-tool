"""The weekly Tier 1 coverage report (G-20): per Tier 1 account, the week's touches, replies, meetings and buying signals.

Counts come from the same timeline reader the account page uses (``engagement.store.account``), so a number here matches the account's timeline.
Roles are the contact's buying-role tag, else persona. Read-only: nothing is written or sent.
"""
from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import String, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.engagement import store
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.marketing_abm.schemas import CoverageReport, CoverageRow
from gtm.platform.types import utc_now_naive

REQUIRED_ROLES = ("economic_buyer", "champion")
_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("persona", String), column("buying_role", String))
_s = IntentSignalRecord


def week_start(day: date | None) -> date:
    """The Monday of the week holding ``day`` (default: this week)."""
    day = day or datetime.now(UTC).date()
    return day - timedelta(days=day.weekday())


async def coverage(session: AsyncSession, week: date | None, now: datetime | None = None) -> CoverageReport:
    now = now or utc_now_naive()
    start = week_start(week)
    lo = datetime(start.year, start.month, start.day)
    hi = lo + timedelta(days=7)
    accounts = (await session.scalars(select(AccountRecord).where(AccountRecord.abm_tier == "tier_1", AccountRecord.deleted_at.is_(None)).order_by(func.lower(AccountRecord.name)))).all()
    ids = [a.id for a in accounts]
    roles: dict[uuid.UUID, str] = {}
    signals: dict[uuid.UUID, int] = {}
    if ids:
        for cid, role, persona in (await session.execute(select(_contacts.c.id, _contacts.c.buying_role, _contacts.c.persona).where(_contacts.c.company_id.in_(ids)))).all():
            roles[cid] = role or persona or "unknown"
        signals = dict((await session.execute(select(_s.company_id, func.count()).where(_s.company_id.in_(ids), _s.triage.is_(None), _s.created_at >= lo, _s.created_at < hi).group_by(_s.company_id))).all())
    rows: list[CoverageRow] = []
    for a in accounts:
        found = await store.account(session, a.id, now)
        week_events = [e for e in found.events if lo <= e.at < hi and e.counts]
        touches = sum(1 for e in week_events if e.side == "rep" and e.kind != "meeting")
        replies = sum(1 for e in week_events if e.side == "client" and e.kind == "reply")
        held = {e.meeting_id or e.activity_id or e.at for e in week_events if e.kind == "meeting"}
        touched = sorted({roles[p] for e in week_events for p in e.persons if p in roles})
        rows.append(CoverageRow(account_id=a.id, name=a.name, domain=a.domain, touches=touches, replies=replies, meetings=len(held), signals=signals.get(a.id, 0),
                                roles_touched=touched, roles_missing=[r for r in REQUIRED_ROLES if r not in touched]))  # fmt: skip
    return CoverageReport(week=start, week_end=start + timedelta(days=6), rows=rows, touches=sum(r.touches for r in rows), replies=sum(r.replies for r in rows),
                          meetings=sum(r.meetings for r in rows), signals=sum(r.signals for r in rows), untouched=sum(1 for r in rows if not (r.touches or r.replies or r.meetings)))  # fmt: skip


def _safe(value: str) -> str:
    return "'" + value if value[:1] in "=+-@" else value


def to_csv(report: CoverageReport) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["account", "domain", "week_start", "touches", "replies", "meetings", "intent_signals", "roles_touched", "required_roles_not_touched"])
    for r in report.rows:
        writer.writerow([_safe(r.name), _safe(r.domain), report.week.isoformat(), r.touches, r.replies, r.meetings, r.signals, " ".join(r.roles_touched), " ".join(r.roles_missing)])
    return out.getvalue()
