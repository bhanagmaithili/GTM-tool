"""What the team will close: the period's wins so far, then the open deals whose
close date falls in it, by forecast category.

The category is the deal's own, the one its page shows (MEDDPICC: commit when
all eight dimensions are confirmed with fresh evidence, pipeline when any isn't
started, best case in between); the AE's own commit flag rides along. The date
is the real close date the AE sets (deals.close_date), not the date of meeting.
By stage and by AE are cut from the same deals, so the two always add up.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.schemas import Forecast, ForecastBucket, ForecastDeal, ForecastPeriod, ForecastRow
from gtm.modules.analytics.vocabulary import QUALIFIED, Stages, geography_of, is_test_deal
from gtm.modules.analytics.window import Window, midnight
from gtm.modules.deals.board import board, today_in
from gtm.modules.deals.filters import DealFilters
from gtm.modules.deals.schemas import DealCard

CATEGORIES = {"commit": "Commit", "best_case": "Best case", "pipeline": "Pipeline"}
NO_AE = "No AE"


def bounds(period: ForecastPeriod, offset: int, today: date) -> tuple[date, date] | None:
    """The calendar week (from Monday), month or quarter `offset` periods from this one, end exclusive; None for any date."""
    if period == "all":
        return None
    if period == "week":
        start = today - timedelta(days=today.weekday()) + timedelta(weeks=offset)
        return start, start + timedelta(days=7)
    months = 1 if period == "month" else 3
    first = today.year * 12 + (today.month - 1) // months * months + offset * months
    return date(first // 12, first % 12 + 1, 1), date((first + months) // 12, (first + months) % 12 + 1, 1)


def title(period: ForecastPeriod, span: tuple[date, date] | None) -> str:
    if span is None:
        return "Every open deal with a close date"
    start = span[0]
    if period == "week":
        return f"Week of {start:%d %b %Y}"
    return f"{start:%B %Y}" if period == "month" else f"Q{(start.month - 1) // 3 + 1} {start.year}"


def _deal(card: DealCard, stages: Stages) -> ForecastDeal:
    return ForecastDeal(
        id=card.id, name=card.name, account=card.account.name if card.account else None, owner=card.owner, stage=card.stage,
        stage_label=stages.label(card.stage), value=card.value, currency=card.currency, close_date=card.close_date,
        category=card.forecast_category, committed=card.commit,
    )  # fmt: skip


def _total(deals: list[ForecastDeal]) -> float:
    return round(sum(deal.value or 0 for deal in deals), 2)


def _rows(deals: list[ForecastDeal], key: Callable[[ForecastDeal], str], names: dict[str, str], won: dict[str, float]) -> list[ForecastRow]:
    grouped: dict[str, list[ForecastDeal]] = defaultdict(list)
    for deal in deals:
        grouped[key(deal)].append(deal)
    rows = []
    for group in grouped.keys() | won.keys():
        items = grouped.get(group, [])
        split = {category: _total([deal for deal in items if deal.category == category]) for category in CATEGORIES}
        rows.append(ForecastRow(key=group, label=names.get(group, NO_AE), deals=len(items), value=_total(items), won=round(won.get(group, 0.0), 2), **split))
    return rows


async def forecast(session: AsyncSession, facts: list[DealFact], stages: Stages, *, period: ForecastPeriod, offset: int,
                   reps: list[str], geographies: set[str], tz: str) -> Forecast:  # fmt: skip
    today = today_in(tz)
    span = bounds(period, offset, today)
    scoped = [
        card for card in (await board(session, DealFilters(owners=tuple(reps)), tz)).items
        if not is_test_deal(card.name) and (not geographies or geography_of(card.geography) in geographies)
    ]  # fmt: skip
    cards = [card for card in scoped if card.stage in stages.order]
    dated = [_deal(card, stages) for card in cards if card.close_date]
    closing = sorted((d for d in dated if span is None or span[0] <= d.close_date < span[1]), key=lambda d: (d.close_date, -(d.value or 0)))

    won: list[DealFact] = []
    if span is not None:
        window = Window(midnight(span[0], ZoneInfo(tz)), midnight(span[1], ZoneInfo(tz)))
        won = [fact for fact in facts if fact.outcome == "won" and fact.ended_at in window]
    won_by_owner: dict[str, float] = defaultdict(float)
    for fact in won:
        won_by_owner[str(fact.owner_id or "")] += fact.value or 0
    won_ids = {fact.id for fact in won}
    won_deals = sorted((_deal(card, stages) for card in scoped if card.id in won_ids), key=lambda d: -(d.value or 0))
    names = {str(card.owner.id): card.owner.name for card in scoped if card.owner}
    order = {stage: rank for rank, stage in enumerate(stages.order)}

    return Forecast(
        period=period, offset=offset, label=title(period, span),
        start=span[0] if span else None, end=span[1] - timedelta(days=1) if span else None,
        won=ForecastBucket(key="won", label="Won", deals=len(won), value=round(sum(f.value or 0 for f in won), 2)) if span else None,
        won_deals=won_deals,
        categories=[
            ForecastBucket(key=key, label=name, deals=len(group), value=_total(group))
            for key, name in CATEGORIES.items() for group in [[d for d in closing if d.category == key]]
        ],
        committed=ForecastBucket(key="committed", label="AE committed", deals=sum(d.committed for d in closing), value=_total([d for d in closing if d.committed])),
        by_owner=sorted(_rows(closing, lambda d: str(d.owner.id) if d.owner else "", names, won_by_owner), key=lambda r: (-(r.won + r.value), r.label)),
        by_stage=sorted(_rows(closing, lambda d: d.stage, {d.stage: d.stage_label for d in closing}, {}), key=lambda r: order.get(r.key, len(order))),
        deals=closing,
        # The same rule as Deals at risk: a close date only counts as passed from Qualified on.
        overdue=sorted((d for d in dated if d.close_date < today and stages.rank(d.stage) >= stages.rank(QUALIFIED)), key=lambda d: d.close_date),
        undated=[_deal(card, stages) for card in cards if not card.close_date and card.stage in stages.dated],
    )  # fmt: skip
