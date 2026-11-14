"""The rest of the pipeline per AE and the speed through it (Weekly Sales Review, section 3).

Days are calendar days, as the deal cards count them. A stall limit is set in business days, so it is shown here as calendar days by adding two
days for every five (the same as two off every seven), and the screen says so.
"""
from __future__ import annotations

import math
import statistics
import uuid
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.journey_tables import users
from gtm.modules.analytics.vocabulary import Stages
from gtm.modules.analytics.window import Window
from gtm.modules.analytics.tables import companies
from gtm.modules.salesreview.schemas import PipelineDeal, RepPipeline, Speed, SpeedRow, StageCell
from gtm.platform.schemas import PersonRef

# The two steps John watches: demo done to qualified lead, and qualified lead to POC agreed.
STEPS = (("demo_done", "qualified_lead", "Demo done to qualified lead"), ("qualified_lead", "poc_agreed", "Qualified lead to POC agreed"))


def calendar_days(business_days: int) -> int:
    return math.ceil(business_days * 7 / 5)


def _age(fact: DealFact, now: datetime) -> float | None:
    return (now - fact.stage_entered_at).total_seconds() / 86400 if fact.stage_entered_at else None


async def per_ae(session: AsyncSession, facts: list[DealFact], stages: Stages, stall: Callable[[str], int | None], window: Window, now: datetime) -> list[RepPipeline]:
    names = dict((await session.execute(select(users.c.id, users.c.name))).all())
    by_ae: dict[uuid.UUID | None, list[DealFact]] = defaultdict(list)
    moved: dict[uuid.UUID | None, int] = defaultdict(int)
    for fact in facts:
        if fact.stage in stages.open and fact.stage in stages.qualified + stages.demo:
            by_ae[fact.owner_id].append(fact)
        for move in fact.moves:
            if move.to_stage in stages.open and move.at in window:
                moved[fact.owner_id] += 1
    account_ids = {fact.company_id for group in by_ae.values() for fact in group if fact.company_id}
    accounts = dict((await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(account_ids)))).all()) if account_ids else {}
    rows = []
    for ae, group in by_ae.items():
        cells = []
        items: list[PipelineDeal] = []
        for stage in (*stages.demo, *stages.qualified):
            inside = [fact for fact in group if fact.stage == stage]
            if not inside:
                continue
            business = stall(stage)
            limit = calendar_days(business) if business else None
            ages = [age for fact in inside if (age := _age(fact, now)) is not None]
            cells.append(StageCell(stage=stage, label=stages.label(stage), deals=len(inside), avg_days=round(statistics.mean(ages), 1) if ages else None, limit_days=limit,
                                   past_limit=sum(limit is not None and (age := _age(fact, now)) is not None and age > limit for fact in inside), value=round(sum(fact.value or 0 for fact in inside), 2)))  # fmt: skip
            items += [PipelineDeal(id=fact.id, name=fact.name, account=accounts.get(fact.company_id), stage=stage, stage_label=stages.label(stage), value=fact.value, currency=fact.currency,
                                   days_in_stage=int(age) if (age := _age(fact, now)) is not None else None, past_limit=bool(limit is not None and age is not None and age > limit), next_step=fact.next_step) for fact in inside]  # fmt: skip
        rows.append(RepPipeline(ae=PersonRef(id=ae, name=names.get(ae) or "AE") if ae else None, deals=len(group), value=round(sum(fact.value or 0 for fact in group), 2), items=sorted(items, key=lambda i: -(i.value or 0)), past_limit=sum(cell.past_limit for cell in cells), moved=moved[ae], stages=cells))
    return sorted(rows, key=lambda row: (-row.deals, (row.ae.name if row.ae else "~").lower()))


def speed(facts: list[DealFact], window: Window, names: dict[uuid.UUID, str]) -> list[Speed]:
    """For each step, the deals that moved into its second stage in the window and the median days since they entered the first."""
    out = []
    for before, after, label in STEPS:
        days: dict[uuid.UUID | None, list[float]] = defaultdict(list)
        for fact in facts:
            entered = {}
            for move in fact.moves:
                entered.setdefault(move.to_stage, move.at)
                if move.to_stage == after and move.at in window and before in entered:
                    days[fact.owner_id].append((move.at - entered[before]).total_seconds() / 86400)
                    break
        everyone = [value for values in days.values() for value in values]
        row = lambda who, values: SpeedRow(who=who, moved=len(values), median_days=round(statistics.median(values), 1) if values else None)  # noqa: E731
        out.append(Speed(from_stage=before, to_stage=after, label=label, team=row(None, everyone),
                         reps=sorted((row(PersonRef(id=ae, name=names.get(ae) or "AE") if ae else None, values) for ae, values in days.items()), key=lambda r: (-r.moved, (r.who.name if r.who else "~").lower()))))  # fmt: skip
    return out
