"""Activity the plan's gate counts, per person, counted the same way as the rebuilt reports.

- Accounts scored: accounts whose ICP tier or score someone changed in the CRM (the audit trail records who).
- Touches: emails sent (manual and Instantly), calls, and LinkedIn and WhatsApp touches.
- Dials: every call, one per call, as the call reports count them.
"""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import DateTime, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.reports import activity_report, calls, mail

_audit = table("audit_log", column("table_name", String), column("row_id", String), column("action", String), column("changes", JSONB),
               column("actor_id", UUID), column("occurred_at", DateTime))  # fmt: skip


@dataclass(frozen=True)
class Activity:
    accounts_scored: Counter[uuid.UUID]
    emails: Counter[uuid.UUID]
    calls: Counter[uuid.UUID]
    social: Counter[uuid.UUID]

    def touches(self, user_id: uuid.UUID) -> int:
        return self.emails[user_id] + self.calls[user_id] + self.social[user_id]


async def load(session: AsyncSession, start: datetime, end: datetime) -> Activity:
    """Everyone's activity in [start, end), naive UTC."""
    a = _audit
    scored = await session.execute(
        select(a.c.actor_id, func.count(func.distinct(a.c.row_id)))
        .where(a.c.table_name == "companies", a.c.action == "update", a.c.actor_id.is_not(None), a.c.occurred_at >= start, a.c.occurred_at < end,
               or_(a.c.changes.has_key("icp_tier"), a.c.changes.has_key("icp_score")))
        .group_by(a.c.actor_id)
    )  # fmt: skip
    emails = Counter({rep: counts.sent for rep, counts in (await mail.counts(session, start, end)).items() if rep})
    dials = Counter(call.rep_id for call in await calls.load(session, start, end) if call.rep_id)
    social: Counter[uuid.UUID] = Counter()
    for (rep, _channel), n in (await activity_report.touches(session, start, end)).items():
        social[rep] += n
    return Activity(accounts_scored=Counter(dict(scored.all())), emails=emails, calls=dials, social=social)
