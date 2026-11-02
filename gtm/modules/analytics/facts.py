"""Each live deal with its stage history, and how it ended: won, lost, disqualified, parked or still open.

A deal's outcome is its current stage: won once it sits in Closed Won, lost in
a stage flagged ``counts_as_lost``, or in one flagged ``lost_after_qualified``
if it had reached Qualified first (before that it was disqualified, not lost).
Anything else that isn't an open stage (On Hold, Backlog, Churned) is left out
of win rates. The moment a deal ended is when it last moved into that stage, except
that a win dates from its real close date when it has one, as the sales plan's
attainment does. Test deals aren't facts at all.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.tables import deals, history
from gtm.modules.analytics.vocabulary import IMPORT_DAY, QUALIFIED, WON, Stages, geography_of, is_test_deal

Outcome = Literal["open", "won", "lost", "disqualified", "parked"]


@dataclass(frozen=True)
class Move:
    at: datetime
    from_stage: str | None
    to_stage: str


@dataclass
class DealFact:
    id: uuid.UUID
    name: str
    company_id: uuid.UUID | None
    owner_id: uuid.UUID | None
    sdr_id: uuid.UUID | None
    geography: str
    source: str | None
    marketing: bool
    value: float | None
    currency: str
    created_at: datetime
    stage: str
    stage_entered_at: datetime | None
    # The date of meeting (deals.close_date_est), which the views have always called the close date.
    close_date: date | None
    next_step: str | None
    # The real close date, set by hand.
    real_close_date: date | None = None
    moves: list[Move] = field(default_factory=list)
    outcome: Outcome = "open"
    # When it last moved into its current stage: the win, the loss, or the parking.
    ended_at: datetime | None = None

    @property
    def imported(self) -> bool:
        """Its created date says nothing about when it began: the import's day, or logged after it had already closed."""
        return self.created_at.date() == IMPORT_DAY or (self.ended_at is not None and self.ended_at < self.created_at)

    @property
    def cycle_days(self) -> float | None:
        """Creation to end, when the created date means something."""
        if self.imported or self.ended_at is None:
            return None
        return (self.ended_at - self.created_at).total_seconds() / 86400

    def reached_before(self, stages: Stages, moment: datetime | None = None) -> int:
        """The furthest open stage (by rank) the deal had reached, up to a moment."""
        ranks = [stages.rank(self.stage)] if moment is None else []
        for move in self.moves:
            if moment is None or move.at <= moment:
                ranks += [stages.rank(move.to_stage), stages.rank(move.from_stage)]
        return max(ranks, default=-1)


def _classify(fact: DealFact, stages: Stages) -> None:
    into = [move.at for move in fact.moves if move.to_stage == fact.stage]
    entered = into[-1] if into else (fact.stage_entered_at or fact.created_at)
    if fact.stage in stages.order:
        fact.outcome = "open"
        return
    fact.ended_at = entered
    if fact.stage == WON:
        fact.outcome = "won"
        # Noon, so the day holds in any workspace time zone.
        fact.ended_at = datetime.combine(fact.real_close_date, time(12)) if fact.real_close_date else entered
    elif fact.stage in stages.lost:
        fact.outcome = "lost"
    elif fact.stage in stages.lost_after_qualified:
        qualified = fact.reached_before(stages, entered) >= stages.rank(QUALIFIED)
        fact.outcome = "lost" if qualified else "disqualified"
    else:
        fact.outcome = "parked"


async def deal_facts(session: AsyncSession, stages: Stages, *, reps: list[uuid.UUID], geographies: set[str]) -> list[DealFact]:
    """Live sales-pipeline deals, the AE filter and geography buckets applied as the classic analytics apply them."""
    d = deals
    stmt = select(d).where(d.c.pipeline_type == "deal", d.c.deleted_at.is_(None))
    if reps:
        stmt = stmt.where(d.c.assigned_to_id.in_(reps))
    facts: dict[uuid.UUID, DealFact] = {}
    for row in (await session.execute(stmt)).all():
        if is_test_deal(row.name):
            continue
        geography = geography_of(row.geography)
        if geographies and geography not in geographies:
            continue
        facts[row.id] = DealFact(
            id=row.id, name=row.name or "Untitled deal", company_id=row.company_id, owner_id=row.assigned_to_id, sdr_id=row.sdr_id,
            geography=geography, source=row.source, marketing=bool(row.is_marketing_lead),
            value=float(row.value) if row.value is not None else None, currency=(row.currency_code or "USD").upper(),
            created_at=row.created_at, stage=row.stage, stage_entered_at=row.stage_entered_at, close_date=row.close_date_est,
            next_step=row.next_step, real_close_date=row.close_date,
        )  # fmt: skip
    if facts:
        moves: dict[uuid.UUID, list[Move]] = defaultdict(list)
        rows = await session.execute(select(history).where(history.c.deal_id.in_(list(facts))).order_by(history.c.changed_at))
        for row in rows.all():
            moves[row.deal_id].append(Move(row.changed_at, row.from_stage, row.to_stage))
        for fact in facts.values():
            fact.moves = moves.get(fact.id, [])
            _classify(fact, stages)
    return list(facts.values())
