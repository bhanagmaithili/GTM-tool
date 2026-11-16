"""The daily expansion check (D42-1): the moments after a go-live, and ahead of a renewal, when a customer is worth a second look.

A deterministic look at Marketing's own milestones, no model and nothing sent. A moment is *due* for ``LOOKBACK_DAYS`` after it arrives, so the first
run on an old roster raises cards only for moments that have just arrived and never floods the board with history. A customer with a card still
waiting, or one declined in the last ``COOL_OFF_DAYS``, is left alone. Each card is the same play card and Marketing task a go-live raises.
Off until an admin turns ``daily_check`` on (Rakesh's word). ``SLOT`` names the work for the Studio slot list if an agent ever writes the cards.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.expansion import service
from gtm.modules.expansion.models import ExpansionMilestoneRecord as Milestone
from gtm.modules.expansion.models import ExpansionPlayRecord as Play

SLOT = "marketing.advocacy.expansion"
LOOKBACK_DAYS = 14
COOL_OFF_DAYS = 90
RENEWAL_LEAD_DAYS = 90
# Trigger key -> (days after the go-live, said in words).
ANNIVERSARIES = {"go_live_90": (90, "90 days after go-live"), "go_live_180": (180, "180 days after go-live"), "go_live_365": (365, "one year after go-live")}
RENEWAL = "renewal_90"


def moments(milestone: Milestone) -> list[tuple[str, date, str]]:
    """Every later moment a milestone has: (trigger key, the day it arrives, in words)."""
    if milestone.kind == "go_live" and milestone.happened_on:
        return [(key, milestone.happened_on + timedelta(days=days), said) for key, (days, said) in ANNIVERSARIES.items()]
    if milestone.kind == "renewal" and milestone.due_on:
        return [(RENEWAL, milestone.due_on - timedelta(days=RENEWAL_LEAD_DAYS), f"renews on {milestone.due_on:%-d %b %Y}")]
    return []


def is_due(arrives: date, today: date) -> bool:
    return arrives <= today <= arrives + timedelta(days=LOOKBACK_DAYS)


async def check(session: AsyncSession, today: date | None = None) -> tuple[int, int]:
    """Raise a play card for each due moment on a customer. Returns (milestones looked at, cards raised). Writes only Marketing's own records and tasks."""
    today = today or service.today()
    rows = list((await session.scalars(select(Milestone).where(Milestone.kind.in_(("go_live", "renewal"))).order_by(Milestone.created_at, Milestone.id).limit(5000))).all())
    due = [(m, key, said) for m in rows for key, arrives, said in moments(m) if is_due(arrives, today)]
    if not due:
        return len(rows), 0
    accounts = {m.account_id for m, _, _ in due}
    customers = await service.customers_of(session, accounts)
    cool = today - timedelta(days=COOL_OFF_DAYS)
    held: set[uuid.UUID] = set(await session.scalars(select(Play.account_id).where(Play.account_id.in_(accounts), (Play.status == "proposed") | ((Play.status == "declined") & (Play.decided_on >= cool)))))
    made = 0
    for milestone, key, said in due:
        if milestone.account_id not in customers or milestone.account_id in held:
            continue
        if await service.raise_play(session, milestone, None, key, said):
            held.add(milestone.account_id)  # one card at a time per customer
            made += 1
    return len(rows), made
