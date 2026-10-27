"""What the period produced: new pipeline, wins, losses, win rate, how long wins took and what they were worth."""
from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.schemas import Outcome, OutcomeRow, Outcomes, Rate
from gtm.modules.analytics.vocabulary import Stages
from gtm.modules.analytics.window import Window
from gtm.modules.deals.vocabulary import ENTITY as DEAL
from gtm.platform.identity import UserRecord
from gtm.platform.picklists import options


def rate(hits: int, of: int) -> Rate:
    return Rate(hits=hits, of=of, pct=round(100.0 * hits / of, 1) if of else None)


def _p75(values: list[float]) -> float | None:
    if not values:
        return None
    return round(statistics.quantiles(values, n=4, method="inclusive")[2] if len(values) > 1 else values[0], 1)


def _value(group: Iterable[DealFact]) -> float:
    return round(sum(fact.value or 0 for fact in group), 2)


def outcome(facts: list[DealFact], window: Window) -> Outcome:
    created = [f for f in facts if f.created_at in window]
    won = [f for f in facts if f.outcome == "won" and f.ended_at in window]
    lost = [f for f in facts if f.outcome == "lost" and f.ended_at in window]
    disqualified = [f for f in facts if f.outcome == "disqualified" and f.ended_at in window]
    cycles = [((f.ended_at or f.created_at) - f.created_at).total_seconds() / 86400 for f in won]
    won_value, lost_value = _value(won), _value(lost)
    valued = [f.value for f in won if f.value]
    return Outcome(
        created=len(created),
        created_value=_value(created),
        won=len(won),
        won_value=won_value,
        lost=len(lost),
        lost_value=lost_value,
        disqualified=len(disqualified),
        win_rate=rate(len(won), len(won) + len(lost)),
        win_rate_by_value=round(100.0 * won_value / (won_value + lost_value), 1) if won_value + lost_value else None,
        cycle_median_days=round(statistics.median(cycles), 1) if cycles else None,
        cycle_p75_days=_p75(cycles),
        average_won_value=round(sum(valued) / len(valued), 2) if valued else None,
    )


def _rows(facts: list[DealFact], window: Window, key: Callable[[DealFact], str], label: Callable[[str], str]) -> list[OutcomeRow]:
    groups: dict[str, list[DealFact]] = defaultdict(list)
    for fact in facts:
        groups[key(fact)].append(fact)
    rows = [OutcomeRow(key=k, label=label(k), **outcome(group, window).model_dump()) for k, group in groups.items()]
    rows = [row for row in rows if row.created or row.won or row.lost]
    return sorted(rows, key=lambda row: (-row.won_value, -row.created_value, row.label.lower()))


async def outcomes(session: AsyncSession, facts: list[DealFact], window: Window, stages: Stages) -> Outcomes:
    sources = {option.value: option.label for option in await options(session, DEAL, "source")}
    owner_ids = {fact.owner_id for fact in facts if fact.owner_id}
    names = {str(u.id): u.name for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_(owner_ids)))} if owner_ids else {}
    return Outcomes(
        period=outcome(facts, window),
        previous=outcome(facts, window.previous),
        by_source=_rows(facts, window, lambda f: f.source or "", lambda k: sources.get(k, k.replace("_", " ").capitalize()) if k else "Unspecified"),
        by_owner=_rows(facts, window, lambda f: str(f.owner_id or ""), lambda k: names.get(k, "Unassigned")),
        lost_stages=sorted(stages.label(s) for s in stages.lost),
        lost_after_qualified_stages=sorted(stages.label(s) for s in stages.lost_after_qualified),
    )
