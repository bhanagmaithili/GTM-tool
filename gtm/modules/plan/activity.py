"""Activity the plan's gate counts, per person, counted the same way as the rebuilt reports.

- Touches: emails sent (manual and Instantly), calls, and LinkedIn touches (WhatsApp is not captured anywhere, so it is not counted).
- Dials: every call, one per call, as the call reports count them.
"""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.reports import activity_report, calls, mail


# The social channels the plan counts; the activity report keeps its own WhatsApp column.
PLAN_CHANNELS = ("linkedin",)


@dataclass(frozen=True)
class Activity:
    emails: Counter[uuid.UUID]
    calls: Counter[uuid.UUID]
    social: Counter[uuid.UUID]

    def touches(self, user_id: uuid.UUID) -> int:
        return self.emails[user_id] + self.calls[user_id] + self.social[user_id]


async def load(session: AsyncSession, start: datetime, end: datetime) -> Activity:
    """Everyone's activity in [start, end), naive UTC."""
    emails = Counter({rep: counts.sent for rep, counts in (await mail.counts(session, start, end)).items() if rep})
    dials = Counter(call.rep_id for call in await calls.load(session, start, end) if call.rep_id)
    social: Counter[uuid.UUID] = Counter()
    for (rep, _channel), n in (await activity_report.touches(session, start, end, PLAN_CHANNELS)).items():
        if rep:
            social[rep] += n
    return Activity(emails=emails, calls=dials, social=social)
