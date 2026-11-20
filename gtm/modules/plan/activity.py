"""Activity the plan's gate counts, per person.

The Quota card's Touches and Dials feed the SDR pay gate (``plan.sdr.card`` -> ``gate``: each touches/dials target at the gate line, or their average, by the plan's ``gate_rule``).
They take the Activity tab's own pass (``analytics.reach``) while ``PAY_GATE_USES_ACTIVITY_PASS`` is True (the default since 20 Nov, Rakesh's decision), so Quota and Activity show the
same number: calls on a deal past the demo, test prospects, calendar answers, and anything at a customer or at an account where a deal is being worked (Partnerships: a partner deal
at Partner fit confirmed or later) are out. False is a one-line off-switch back to the rule they had before (the report loaders, with no outreach-only exclusion).

The figures beside them (emails, LinkedIn, people who answered) have no target, are outside the gate, and always come from the Activity pass.
"""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import reach as reach_rules
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.reports import activity_report, calls, mail

# The social channels the plan counts; the activity report keeps its own WhatsApp column.
PLAN_CHANNELS = ("linkedin",)
# Rakesh, 20 Nov: new counts everywhere, the gate included. False is a documented off-switch back to the report loaders' numbers (no outreach-only exclusion).
PAY_GATE_USES_ACTIVITY_PASS = True


@dataclass(frozen=True)
class Activity:
    # What the gate counts (Touches, Dials): see the module note.
    emails: Counter[uuid.UUID]
    calls: Counter[uuid.UUID]
    social: Counter[uuid.UUID]
    # The Activity tab's own numbers, shown beside them.
    activity_emails: Counter[uuid.UUID]
    activity_social: Counter[uuid.UUID]
    responded: Counter[uuid.UUID]

    def touches(self, user_id: uuid.UUID) -> int:
        return self.emails[user_id] + self.calls[user_id] + self.social[user_id]


async def load(session: AsyncSession, start: datetime, end: datetime) -> Activity:
    """Everyone's activity in [start, end), naive UTC."""
    reach = await reach_rules.load(session, start, end, await load_stages(session))
    work = {rep: w for rep, w in reach.by_rep.items() if rep is not None}
    shown = Counter({rep: w.emails for rep, w in work.items()}), Counter({rep: w.calls for rep, w in work.items()}), Counter({rep: w.linkedin for rep, w in work.items()})
    if PAY_GATE_USES_ACTIVITY_PASS:
        gate = shown
    else:
        gate_emails = Counter({rep: counts.sent for rep, counts in (await mail.counts(session, start, end, False)).items() if rep})
        gate_calls = Counter(call.rep_id for call in await calls.load(session, start, end, None, False) if call.rep_id)
        gate_social: Counter[uuid.UUID] = Counter()
        for (rep, _channel), n in (await activity_report.touches(session, start, end, PLAN_CHANNELS, None, False)).items():
            if rep:
                gate_social[rep] += n
        gate = gate_emails, gate_calls, gate_social
    return Activity(
        emails=gate[0], calls=gate[1], social=gate[2], activity_emails=shown[0], activity_social=shown[2],
        responded=Counter({rep: len(w.responded) for rep, w in work.items()}),
    )  # fmt: skip
