"""The open pipeline split into what's really pipeline, what's in demos and what's still early, then what's moving and what isn't."""
from __future__ import annotations

import statistics
import uuid
from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.journey_schemas import AeDeals, DealOutcome, DealsAnswer, MoneyGroup, StageRow, TopDeal
from gtm.modules.analytics.journey_tables import cycle_state, meetings, open_deals as deal_rows, qualifications, users
from gtm.modules.analytics.outcomes import outcome, rate
from gtm.modules.analytics.vocabulary import IMPORT_DAY, WON, Stages
from gtm.modules.analytics.window import Window
from gtm.platform.types import utc_now_naive

TOP_DEALS = 8


async def momentum_of(session: AsyncSession) -> dict[uuid.UUID, str]:
    return {row.deal_id: row.momentum for row in (await session.execute(select(cycle_state))).all() if row.momentum}


def group_of(facts: Iterable[DealFact], stage_names: Iterable[str]) -> MoneyGroup:
    names = set(stage_names)
    chosen = [fact for fact in facts if fact.stage in names]
    return MoneyGroup(deals=len(chosen), value=round(sum(fact.value or 0 for fact in chosen), 2), no_value=sum(not fact.value for fact in chosen))


def stage_rows(facts: list[DealFact], stages: Stages, momentum: dict[uuid.UUID, str]) -> list[StageRow]:
    now = utc_now_naive()
    rows = []
    for stage in (*stages.open, WON):
        group = [fact for fact in facts if fact.stage == stage]
        if not group:
            continue
        ages = [(now - fact.stage_entered_at).total_seconds() / 86400 for fact in group if fact.stage_entered_at]
        rows.append(StageRow(
            id=stage, label=stages.label(stage), deals=len(group), value=round(sum(fact.value or 0 for fact in group), 2), no_value=sum(not fact.value for fact in group),
            med_days=round(statistics.median(ages)) if ages and stage != WON else None,
            on_track=sum(momentum.get(fact.id) == "on_track" for fact in group), slowing=sum(momentum.get(fact.id) == "slowing" for fact in group),
            stalled=sum(momentum.get(fact.id) == "stalled" for fact in group),
        ))  # fmt: skip
    return rows


async def deals_view(session: AsyncSession, facts: list[DealFact], window: Window, stages: Stages, *, reps: list[uuid.UUID]) -> DealsAnswer:
    mine = [fact for fact in facts if not reps or fact.owner_id in reps or fact.sdr_id in reps]
    open_deals = [fact for fact in mine if fact.stage in stages.open]
    momentum = await momentum_of(session)
    names = dict((await session.execute(select(users.c.id, users.c.name))).all())

    by_ae: dict[uuid.UUID | None, AeDeals] = {}
    for fact in open_deals:
        row = by_ae.setdefault(fact.owner_id, AeDeals(id=fact.owner_id, name=names.get(fact.owner_id) or "No AE", open=0, qualified=0, qualified_value=0, demo=0, early=0, stalled=0, no_value=0))
        row.open += 1
        row.no_value += not fact.value
        row.stalled += momentum.get(fact.id) == "stalled"
        if fact.stage in stages.qualified:
            row.qualified += 1
            row.qualified_value = round(row.qualified_value + (fact.value or 0), 2)
        elif fact.stage in stages.demo:
            row.demo += 1
        else:
            row.early += 1

    top = sorted((fact for fact in open_deals if fact.stage in stages.qualified), key=lambda fact: -(fact.value or 0))[:TOP_DEALS]
    period = outcome(mine, window)
    held_cutoff = utc_now_naive()
    unmarked = await session.scalar(
        select(func.count()).select_from(meetings).where(meetings.c.is_internal.is_(False), meetings.c.status == "scheduled", meetings.c.scheduled_at < held_cutoff)
    )  # fmt: skip
    return DealsAnswer(
        qualified=group_of(open_deals, stages.qualified), demo=group_of(open_deals, stages.demo), early=group_of(open_deals, stages.early),
        outcome=DealOutcome(won=period.won, won_value=period.won_value, lost=period.lost, win_rate=rate(period.won, period.won + period.lost)),
        on_track=sum(momentum.get(fact.id) == "on_track" for fact in open_deals), slowing=sum(momentum.get(fact.id) == "slowing" for fact in open_deals),
        stalled=sum(momentum.get(fact.id) == "stalled" for fact in open_deals),
        stages=stage_rows(mine, stages, momentum),
        by_ae=sorted(by_ae.values(), key=lambda row: (-row.qualified_value, -row.open, row.name)),
        top=[TopDeal(id=fact.id, name=fact.name, stage=stages.label(fact.stage), value=fact.value, close_date=fact.real_close_date, ae=names.get(fact.owner_id), momentum=momentum.get(fact.id)) for fact in top],
        deals_total=len(mine), import_day=sum(fact.created_at.date() == IMPORT_DAY for fact in mine), with_acv=await _with_acv(session),
        meetings_unmarked=unmarked or 0, first_meetings_marked=await session.scalar(select(func.count()).select_from(qualifications)) or 0,
    )  # fmt: skip


async def _with_acv(session: AsyncSession) -> int:
    return await session.scalar(select(func.count()).select_from(deal_rows).where(deal_rows.c.deleted_at.is_(None), deal_rows.c.pipeline_type == "deal", deal_rows.c.first_year_acv.is_not(None))) or 0
