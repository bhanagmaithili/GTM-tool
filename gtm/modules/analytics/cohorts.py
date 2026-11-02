"""Conversion that means something: deals grouped by the month they were created, followed to every stage they reached.

Period-flow conversion (moves into a stage this month ÷ moves into the stage
before it) mixes deals from different months whenever the sales cycle is longer
than the period. A cohort follows the same deals all the way, so each rate is
"of the deals created in March, how many got to a POC". Reaching a later stage
counts the ones skipped on the way; cohorts younger than the typical time to win
are flagged, since their deals haven't had time to convert.
"""
from __future__ import annotations

import statistics
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.outcomes import _p75, rate
from gtm.modules.analytics.schemas import Cohort, Cohorts, CohortStep, Exit
from gtm.modules.analytics.vocabulary import WON, Stages
from gtm.platform.types import utc_now_naive


def steps_of(stages: Stages) -> list[str]:
    """Every open stage after the first (where deals wait to be worked), then Closed Won."""
    return [*stages.order[1:], WON]


def _first_reached(fact: DealFact, rank: int, stages: Stages) -> datetime | None:
    moments = [move.at for move in fact.moves if stages.rank(move.to_stage) >= rank]
    if moments:
        return min(moments)
    return (fact.stage_entered_at or fact.created_at) if stages.rank(fact.stage) >= rank else None


def _cohort(month: str, label: str, group: list[DealFact], steps: list[str], stages: Stages, young: bool) -> Cohort:
    reached = {fact.id: fact.reached_before(stages) for fact in group}
    rows: list[CohortStep] = []
    previous = len(group)
    for step in steps:
        rank = stages.rank(step)
        hits = [fact for fact in group if reached[fact.id] >= rank]
        days = [((_first_reached(f, rank, stages) or f.created_at) - f.created_at).total_seconds() / 86400 for f in hits]
        days = [max(d, 0.0) for d in days]
        rows.append(
            CohortStep(
                key=step, label=stages.label(step), reached=len(hits), conversion=rate(len(hits), previous),
                median_days=round(statistics.median(days), 1) if days else None, p75_days=_p75(days),
            )  # fmt: skip
        )
        previous = len(hits)
    outcomes = Counter(fact.outcome for fact in group)
    return Cohort(month=month, label=label, deals=len(group), steps=rows, open=outcomes["open"], lost=outcomes["lost"], disqualified=outcomes["disqualified"], young=young)


def cohorts(facts: list[DealFact], stages: Stages, tz: ZoneInfo, months: int = 6) -> Cohorts:
    now = utc_now_naive()
    local = lambda moment: moment.replace(tzinfo=timezone.utc).astimezone(tz)  # noqa: E731
    today = local(now).date()
    keys: list[str] = []
    year, month = today.year, today.month
    for _ in range(months):
        keys.insert(0, f"{year:04d}-{month:02d}")
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)

    steps = steps_of(stages)
    wins = [f for f in facts if f.outcome == "won" and f.ended_at and now - f.ended_at <= timedelta(days=365)]
    cycles = [days for f in wins if (days := f.cycle_days) is not None]
    typical = round(statistics.median(cycles), 1) if cycles else None

    grouped: dict[str, list[DealFact]] = {key: [] for key in keys}
    for fact in facts:
        if fact.imported:
            continue
        key = local(fact.created_at).strftime("%Y-%m")
        if key in grouped:
            grouped[key].append(fact)
    rows = []
    for key in keys:
        start = datetime(int(key[:4]), int(key[5:]), 1)
        age = (today - start.date()).days
        rows.append(_cohort(key, start.strftime("%b %Y"), grouped[key], steps, stages, young=typical is not None and age < typical))

    everyone = [fact for key in keys for fact in grouped[key]]
    ended = [f for f in everyone if f.outcome in ("lost", "disqualified", "parked")]
    exits = Counter()
    for fact in ended:
        furthest = fact.reached_before(stages, fact.ended_at)
        after = stages.order[furthest] if 0 <= furthest < len(stages.order) else stages.order[0] if stages.order else ""
        exits[(after, fact.stage)] += 1
    return Cohorts(
        steps=steps,
        labels=[stages.label(step) for step in steps],
        cohorts=rows,
        total=_cohort("all", f"Last {months} months", everyone, steps, stages, young=False),
        exits=[
            Exit(after=after, after_label=stages.label(after), stage=stage, stage_label=stages.label(stage), deals=count)
            for (after, stage), count in sorted(exits.items(), key=lambda item: (-item[1], item[0]))
        ],
        typical_days_to_win=typical,
    )
