"""The first time each account reached each step of a deal, and who gets the credit: the deal's AE, and its SDR or the account's."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.journey_tables import accounts
from gtm.modules.analytics.window import Window

STEP_OF_STAGE = {
    "demo_scheduled": "meeting", "demo_done": "demo_done", "qualified_lead": "qualified", "poc_agreed": "poc", "poc_wip": "poc", "poc_done": "poc",
    "commercial_negotiation": "commercial", "msa_review": "commercial", "workshop": "commercial",
}  # fmt: skip


@dataclass(frozen=True)
class Milestone:
    step: str
    at: datetime
    account: uuid.UUID
    ae: uuid.UUID | None
    sdr: uuid.UUID | None

    def credits(self, rep: uuid.UUID, role: str) -> bool:
        """An AE's numbers are the deals they own, an SDR's the deals they sourced; anyone else's, either."""
        if role == "ae":
            return self.ae == rep
        return self.sdr == rep if role == "sdr" else rep in (self.ae, self.sdr)


async def milestones(session: AsyncSession, facts: Iterable[DealFact]) -> list[Milestone]:
    sdr_of = dict((await session.execute(select(accounts.c.id, accounts.c.sdr_id))).all())
    first: dict[tuple[uuid.UUID, str], Milestone] = {}
    for fact in facts:
        key = fact.company_id or fact.id
        reached = [(STEP_OF_STAGE[move.to_stage], move.at) for move in fact.moves if move.to_stage in STEP_OF_STAGE]
        if fact.outcome == "won" and fact.ended_at:
            reached.append(("won", fact.ended_at))
        for step, at in reached:
            held = first.get((key, step))
            if held is None or at < held.at:
                first[(key, step)] = Milestone(step, at, key, fact.owner_id, fact.sdr_id or sdr_of.get(fact.company_id))
    return list(first.values())


def count(items: Iterable[Milestone], step: str, window: Window, reps: Iterable[tuple[uuid.UUID, str]] = ()) -> int:
    """Accounts reaching a step in the period, credited to any of these (rep, role) pairs; the whole team's with none."""
    pairs = list(reps)
    return sum(item.step == step and item.at in window and (not pairs or any(item.credits(rep, role) for rep, role in pairs)) for item in items)
