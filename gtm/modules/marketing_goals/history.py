"""The target history rule and the progress colour, as pure functions (no database), so every page and Analytics judge a period the same way.

A target is never edited: changing it appends a row with an effective-from date. The target in effect for a period is the latest-appended row whose effective-from is on or before the period's start; two rows
on the same date go to the later one. A period before the first row had no target. A past period is therefore always judged against the target that applied then.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from gtm.platform.errors import Unprocessable


@dataclass(frozen=True)
class TargetRow:
    target: Decimal
    effective_from: date
    at: datetime


def period_start(measured: str, day: date) -> date:
    """The first day of the week (Monday), month or quarter that holds ``day``; a goal measured by a date has one period, which starts when it is looked at."""
    if measured == "week":
        return day - timedelta(days=day.weekday())
    if measured == "month":
        return day.replace(day=1)
    if measured == "quarter":
        return date(day.year, 3 * ((day.month - 1) // 3) + 1, 1)
    if measured == "date":
        return day
    raise Unprocessable("Measured is each week, each month, each quarter or by a date.")


def target_in_effect(rows: list[TargetRow], start: date) -> Decimal | None:
    """The target that applied to the period that began on ``start``; None when no target had been set yet."""
    live = [r for r in rows if r.effective_from <= start]
    return max(live, key=lambda r: (r.effective_from, r.at)).target if live else None


def current_target(rows: list[TargetRow], today: date) -> Decimal | None:
    """The target in effect today (the latest one whose date has come); what a goal card shows now."""
    return target_in_effect(rows, today)


def effective_date(choice: str, measured: str, today: date, chosen: date | None) -> date:
    """When a new target applies from. A chosen date earlier than the current period would re-judge a past period, so it is refused."""
    if choice == "today":
        return today
    if choice == "period_start":
        return period_start(measured, today)
    if choice == "date":
        if chosen is None:
            raise Unprocessable("Choose the date the new target applies from.")
        if chosen < period_start(measured, today):
            raise Unprocessable("A target cannot apply from before the current period: earlier periods keep the target that applied then.")
        return chosen
    raise Unprocessable("Effective from is the start of the current period, today, or a date you choose.")


def judge(value: float | Decimal | None, target: float | Decimal | None, red_below: float = 50.0, orange_below: float = 75.0) -> str | None:
    """red below the first threshold, orange below the second, green from there up; None when there is no value or no target to judge against."""
    if value is None or target is None or float(target) == 0:
        return None
    pct = float(value) / float(target) * 100
    return "red" if pct < red_below else "orange" if pct < orange_below else "green"
