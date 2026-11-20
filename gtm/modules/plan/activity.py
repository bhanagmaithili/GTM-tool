"""Activity the plan's gate counts, per person: the Activity tab's own pass (``analytics.reach``), so Quota and Activity show the same number for the same person and period.

- Touches: emails sent, calls, and LinkedIn connection requests and messages (WhatsApp is not captured anywhere, so it is not counted).
- Dials: every call, one per call.
- Responded: the people who answered (a connected call, an email back, a LinkedIn reply).
Calls on a deal past the demo, test prospects and anything at an account where a deal is being worked or that is a customer are out, as they are on the Activity tab.
"""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import reach as reach_rules
from gtm.modules.analytics.vocabulary import load_stages

# The social channels the plan counts; the activity report keeps its own WhatsApp column.
PLAN_CHANNELS = ("linkedin",)


@dataclass(frozen=True)
class Activity:
    emails: Counter[uuid.UUID]
    calls: Counter[uuid.UUID]
    social: Counter[uuid.UUID]
    responded: Counter[uuid.UUID]

    def touches(self, user_id: uuid.UUID) -> int:
        return self.emails[user_id] + self.calls[user_id] + self.social[user_id]


async def load(session: AsyncSession, start: datetime, end: datetime) -> Activity:
    """Everyone's activity in [start, end), naive UTC."""
    reach = await reach_rules.load(session, start, end, await load_stages(session))
    work = {rep: w for rep, w in reach.by_rep.items() if rep is not None}
    return Activity(
        emails=Counter({rep: w.emails for rep, w in work.items()}), calls=Counter({rep: w.calls for rep, w in work.items()}),
        social=Counter({rep: w.linkedin for rep, w in work.items()}), responded=Counter({rep: len(w.responded) for rep, w in work.items()}),
    )  # fmt: skip
