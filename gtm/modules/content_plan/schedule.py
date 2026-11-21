"""Where a channel's slots fall (spec 4.2). Pure date arithmetic, no database: ``slot_dates`` for a goal, today and the company holidays."""
from __future__ import annotations

from datetime import date, timedelta

from gtm.modules.content_plan.output_goal import ONCE, OutputGoal
from gtm.modules.content_sequences.service import add_months

LEAD_BUSINESS_DAYS = 3  # a slot starts this many working days before its publish date (the requirements: the step runs on the start day, 3 working days before publish); the flexible step list owns it later


def is_working(day: date, holidays: frozenset[date]) -> bool:
    return day.weekday() < 5 and day not in holidays


def next_working(day: date, holidays: frozenset[date]) -> date:
    while not is_working(day, holidays):
        day += timedelta(days=1)
    return day


def shift_working(day: date, n: int, holidays: frozenset[date]) -> date:
    """``day`` moved by n working days (negative = earlier)."""
    step = 1 if n >= 0 else -1
    left = abs(n)
    while left:
        day += timedelta(days=step)
        if is_working(day, holidays):
            left -= 1
    return day


def working_days_between(a: date, b: date, holidays: frozenset[date]) -> int:
    """How many working days b is after a (negative when before)."""
    if a == b:
        return 0
    lo, hi, sign = (a, b, 1) if a < b else (b, a, -1)
    count, day = 0, lo
    while day < hi:
        day += timedelta(days=1)
        if is_working(day, holidays):
            count += 1
    return count * sign


def _next_start(goal: OutputGoal, start: date) -> date:
    if goal.period == "week":
        return start + timedelta(days=7)
    if goal.period == "fortnight":
        return start + timedelta(days=14)
    return add_months(start, {"month": 1, "quarter": 3, "year": 12}[goal.period])


def slot_dates(goal: OutputGoal, today: date, holidays: frozenset[date] = frozenset()) -> list[date]:
    """The publish dates to have slots for, from today to the 'create slots ahead' horizon, never before the start date or after the end date.

    Each period (from the start date, stepping by the period) gets ``units`` slots: spread over its publish days when some are ticked, else evenly over its working days. A slot that falls on a company
    holiday (when skipping them) moves to the next working day; one slot per day, so a period with more units than days gets as many as there are days."""
    if goal.starts_on is None:
        return []
    lower, upper = max(today, goal.starts_on), today + timedelta(weeks=goal.ahead_weeks)
    if goal.ends_on is not None:
        upper = min(upper, goal.ends_on)
    skip = holidays if goal.skip_holidays else frozenset()
    if goal.period == ONCE:  # one slot, on the start date (the next working day if it is not one); never before today; none when it is beyond the window or the end date
        day = next_working(max(goal.starts_on, today), skip)
        return [day] if day <= upper else []
    out: list[date] = []
    taken: set[date] = set()
    start = goal.starts_on
    while start <= upper:
        end = _next_start(goal, start)
        if end > lower:
            days, day = [], start
            while day < end:
                if (day.weekday() in goal.publish_days) if goal.publish_days else day.weekday() < 5:
                    days.append(day)
                day += timedelta(days=1)
            used: set[int] = set()
            for i in range(goal.units):
                if not days or len(used) >= len(days):
                    break
                idx = int((i + 0.5) * len(days) / goal.units)
                while idx in used:
                    idx = (idx + 1) % len(days)
                used.add(idx)
                chosen = days[idx]
                if chosen in skip:
                    chosen = next_working(chosen + timedelta(days=1), skip)
                while chosen in taken:
                    chosen = next_working(chosen + timedelta(days=1), skip)
                taken.add(chosen)
                if lower <= chosen <= upper:
                    out.append(chosen)
        start = end
    return sorted(set(out))
