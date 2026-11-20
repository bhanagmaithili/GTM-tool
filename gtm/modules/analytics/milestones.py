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
    "discovery_scheduled": "meeting", "discovery_done": "demo_done", "demo_scheduled": "meeting", "demo_done": "demo_done", "qualified_lead": "qualified", "poc_agreed": "poc", "poc_wip": "poc", "poc_done": "poc",
    "commercial_negotiation": "commercial", "msa_review": "commercial", "workshop": "commercial",
}  # fmt: skip


@dataclass(frozen=True)
class Milestone:
    step: str
    at: datetime
    account: uuid.UUID
    deal: uuid.UUID
    ae: uuid.UUID | None
    sdr: uuid.UUID | None

    def credits(self, rep: uuid.UUID, role: str) -> bool:
        """An AE's numbers are the deals they own, an SDR's the deals they sourced; anyone else's, either."""
        if role == "ae":
            return self.ae == rep
        return self.sdr == rep if role == "sdr" else rep in (self.ae, self.sdr)


async def milestones(session: AsyncSession, facts: Iterable[DealFact]) -> list[Milestone]:
    """Every time a deal moved into a step, and the win on its own date."""
    sdr_of = dict((await session.execute(select(accounts.c.id, accounts.c.sdr_id))).all())
    items = []
    for fact in facts:
        reached = [(STEP_OF_STAGE[move.to_stage], move.at) for move in fact.moves if move.to_stage in STEP_OF_STAGE]
        if fact.outcome == "won" and fact.ended_at:
            reached.append(("won", fact.ended_at))
        sdr = fact.sdr_id or sdr_of.get(fact.company_id)
        items += [Milestone(step, at, fact.company_id or fact.id, fact.id, fact.owner_id, sdr) for step, at in reached]
    return items


def first_times(items: Iterable[Milestone], step: str) -> list[Milestone]:
    """Each account's first time at a step. A tie goes to the lower deal id, so a number and its list pick the same deal."""
    first: dict[uuid.UUID, Milestone] = {}
    for item in items:
        if item.step == step and (item.account not in first or (item.at, item.deal) < (first[item.account].at, first[item.account].deal)):
            first[item.account] = item
    return list(first.values())


def deal_ids(items: Iterable[Milestone], step: str, window: Window, reps: Iterable[tuple[uuid.UUID, str]]) -> set[uuid.UUID]:
    """The deals credited to these (rep, role) pairs that moved into a step in the period. A rep's number and the list behind it are this set."""
    pairs = list(reps)
    return {item.deal for item in items if item.step == step and item.at in window and any(item.credits(rep, role) for rep, role in pairs)}


def count(items: Iterable[Milestone], step: str, window: Window, reps: Iterable[tuple[uuid.UUID, str]] = ()) -> int:
    """The team's number: accounts reaching a step for the first time in the period, each once. With (rep, role) pairs, the
    deals credited to them that moved into it in the period, each once, which is what the lists behind a rep's numbers hold."""
    pairs = list(reps)
    if pairs:
        return len(deal_ids(items, step, window, pairs))
    return sum(item.at in window for item in first_times(items, step))


def first_ids(items: Iterable[Milestone], step: str, window: Window) -> set[uuid.UUID]:
    """The team's list: the deal of each account's first time at a step, when that was in the period. ``count`` without pairs is this set's length."""
    return {item.deal for item in first_times(items, step) if item.at in window}


def new_ids(items: Iterable[Milestone], step: str, window: Window, rep: uuid.UUID, role: str) -> set[uuid.UUID]:
    """The deals, one per account, whose account reached a step for the first time in the period on a deal credited to this person."""
    return {item.deal for item in first_times(items, step) if item.at in window and item.credits(rep, role)}


def new_for(items: Iterable[Milestone], step: str, window: Window, rep: uuid.UUID, role: str) -> int:
    """The team's number, for one person: the accounts reaching a step for the first time in the period on a deal credited to them."""
    return len(new_ids(items, step, window, rep, role))
