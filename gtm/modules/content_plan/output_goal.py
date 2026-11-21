"""A channel's output goal (spec 4.2), read from the channel's typed setup: how much it makes and when, which is what Plan's slots are created from.

It is the "Output goal and schedule" section of ``mp_channel.setup`` (Phase 1 track A's ``setup_spec.OUTPUT``): units per period, period, publish days, create slots ahead, starts on, ends / end date and skip
company holidays. Units and period are also the channel's Target output (``target_count`` / ``target_per``), which wins when the setup has none. Plan never writes this; the channel setup page does.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from gtm.modules.marketing_plan import workflows
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.marketing_plan.setup_spec import PERIODS

SECTION = "Output goal and schedule"
UNITS = (1, 2, 3, 4, 5, 6, 8, 10)
PERIOD_KEYS = tuple(p for p, _ in PERIODS)  # week, fortnight, month, quarter, year
AHEAD_WEEKS = (1, 2, 3, 4, 8)
DEFAULT_AHEAD = 2
ONCE = "once"  # period of a one-off project channel (target_per "once")
DAYS = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4}


@dataclass(frozen=True)
class OutputGoal:
    units: int
    period: str
    publish_days: tuple[int, ...] = field(default_factory=tuple)  # 0 = Monday .. 4 = Friday; empty spreads evenly over the working days
    ahead_weeks: int = DEFAULT_AHEAD
    starts_on: date | None = None  # required: no slots are made without it
    ends_on: date | None = None
    skip_holidays: bool = True


def _date(raw: object) -> date | None:
    try:
        return date.fromisoformat(str(raw)) if raw else None
    except ValueError:
        return None


def _int(raw: object) -> int | None:
    try:
        return int(str(raw))
    except (TypeError, ValueError):
        return None


def of_channel(channel: ChannelRecord) -> OutputGoal | None:
    """The goal of this channel, or None when it has no units and period yet."""
    saved = dict(((channel.setup or {}).get("sections") or {}).get(SECTION) or {})
    units = _int(saved.get("units")) or channel.target_count
    period = saved.get("period") or (channel.target_per if channel.target_per in (*PERIOD_KEYS, ONCE) else None)
    if period == ONCE:  # a one-off project channel (ROI calculator, Benchmark report): one slot in all, whatever the units say
        units = 1
    if units not in UNITS or period not in (*PERIOD_KEYS, ONCE):
        return None
    days = tuple(sorted({DAYS[d] for d in saved.get("publish_days") or [] if d in DAYS}))
    ahead = _int(saved.get("create_ahead"))
    ends_on = _date(saved.get("ends_on")) if saved.get("ends") == "date" else None
    return OutputGoal(units=units, period=period, publish_days=days, ahead_weeks=ahead if ahead in AHEAD_WEEKS else DEFAULT_AHEAD, starts_on=_date(saved.get("starts_on")), ends_on=ends_on,
                      skip_holidays=saved.get("skip_holidays") is not False)  # fmt: skip


def status_of(channel: ChannelRecord) -> str:
    """active | paused | draft | parked: only an Active channel gets new slots (Paused is the setup's simple pause: it stops new slots and nothing else)."""
    return workflows.status_of(channel)[0]
