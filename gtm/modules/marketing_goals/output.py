"""The channel's output goal as the channel page shows it: the units per period and the schedule, read from the channel (target_count / target_per and its setup's 'Output goal and schedule' section). Read only."""
from __future__ import annotations

from typing import Any

from gtm.modules.marketing_goals.schemas import OutputGoal
from gtm.modules.marketing_plan import target
from gtm.modules.marketing_plan.models import ChannelRecord

SECTION = "Output goal and schedule"


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def output_goal(channel: ChannelRecord) -> OutputGoal:
    saved = (((channel.setup or {}).get("sections") or {}).get(SECTION)) or {}
    units = channel.target_count if channel.target_count is not None else _int(saved.get("units"))
    period = channel.target_per or (str(saved["period"]) if saved.get("period") else None)
    days = saved.get("publish_days")
    ends = saved.get("ends_on") if saved.get("ends") == "date" else None
    return OutputGoal(
        label=target.label(units, period) if units is not None and period else None, units=units, period=period,
        publish_days=[str(d) for d in days] if isinstance(days, list) else [], create_ahead_weeks=_int(saved.get("create_ahead")),
        starts_on=str(saved["starts_on"]) if saved.get("starts_on") else None, ends_on=str(ends) if ends else None,
        skip_holidays=saved.get("skip_holidays") if isinstance(saved.get("skip_holidays"), bool) else None, new_flow=bool(channel.new_flow),
    )
