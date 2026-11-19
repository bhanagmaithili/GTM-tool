"""The partner pipeline's own stages (spec 46.5), kept apart from the sales ones.

Stored in ``workspace_settings.partner_stage_settings`` and ``partner_funnel_config`` in the same shapes as the sales
columns, so one set of rules reads both; Settings > Pipeline edits whichever workspace it's in. Ids start ``p_`` so a
partner stage can never be read as a sales one (``closed_won`` stays sales only).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Integer, column, select, table
from sqlalchemy.dialects.postgresql import JSONB

DEFAULT_STAGES: list[dict[str, str]] = [
    {"id": "p_identified", "label": "IDENTIFIED", "group": "active", "color": "#8b5cf6"},
    {"id": "p_first_meeting_scheduled", "label": "MEETING SCHEDULED", "group": "active", "color": "#4f6ddf"},
    {"id": "p_first_meeting_done", "label": "MEETING DONE", "group": "active", "color": "#1d4ed8"},
    {"id": "p_fit_confirmed", "label": "PARTNER FIT CONFIRMED", "group": "active", "color": "#6d5efc"},
    {"id": "p_pilot_scoping", "label": "PILOT SCOPING", "group": "active", "color": "#0ea5e9"},
    {"id": "p_pilot_live", "label": "PILOT LIVE", "group": "active", "color": "#06b6d4"},
    {"id": "p_agreement", "label": "PARTNER AGREEMENT", "group": "active", "color": "#f59e0b"},
    {"id": "p_signed", "label": "SIGNED", "group": "active", "color": "#22c55e"},
    {"id": "p_enabled", "label": "ENABLED", "group": "active", "color": "#14b8a6"},
    {"id": "p_active", "label": "ACTIVE", "group": "active", "color": "#16a34a"},
    {"id": "p_not_a_fit", "label": "NOT A FIT", "group": "closed", "color": "#9ca3af"},
    {"id": "p_on_hold", "label": "ON HOLD", "group": "closed", "color": "#7c3aed"},
    {"id": "p_lost", "label": "LOST", "group": "closed", "color": "#7c8da4"},
    {"id": "p_dormant", "label": "DORMANT", "group": "closed", "color": "#94a3b8"},
]
_OPEN = ["p_identified", "p_first_meeting_scheduled", "p_first_meeting_done", "p_fit_confirmed", "p_pilot_scoping", "p_pilot_live", "p_agreement",
         "p_signed", "p_enabled", "p_active"]  # fmt: skip
# Open and past Identified: a partner deal that counts as In Pipeline (Sales draws the same line at Demo scheduled).
FROM_FIRST_MEETING = tuple(stage for stage in _OPEN if stage != "p_identified")
# The funnel cards, in the sales shape: early talks, the pilot and agreement, then signed partners.
DEFAULT_FUNNEL: dict[str, list[str]] = {
    "active": _OPEN,
    "inactive": ["p_not_a_fit", "p_on_hold", "p_lost", "p_dormant"],
    "tofu": ["p_identified", "p_first_meeting_scheduled", "p_first_meeting_done", "p_fit_confirmed"],
    "mofu": ["p_pilot_scoping", "p_pilot_live", "p_agreement"],
    "bofu": ["p_signed", "p_enabled", "p_active"],
}
DEFAULT_STALL_DAYS: dict[str, int] = {"p_first_meeting_done": 14, "p_fit_confirmed": 21, "p_pilot_scoping": 21, "p_pilot_live": 30, "p_agreement": 21}
DEFAULT_PROBABILITIES: dict[str, float] = {}
# Stage notes as in sales (46.5): the closed lanes, and Signed as sales has Closed won. Lost always counts as lost; Not a fit
# and Dormant only once the partner was qualified, as in sales. Migration 250 adds these to a workspace's saved rules.
STAGE_RULES: list[dict[str, object]] = [
    {"value": "p_signed", "label": "Signed", "flags": {"shows_close_date": True, "needs_note": True}},
    {"value": "p_not_a_fit", "label": "Not a fit", "flags": {"requires_close_reason": True, "lost_after_qualified": True, "needs_note": True}},
    {"value": "p_on_hold", "label": "On hold", "flags": {"asks_close_reason": True, "needs_note": True}},
    {"value": "p_lost", "label": "Lost", "flags": {"requires_close_reason": True, "counts_as_lost": True, "needs_note": True}},
    {"value": "p_dormant", "label": "Dormant", "flags": {"lost_after_qualified": True, "needs_note": True}},
]
# Where a partner deal starts, and the stage On hold's revisit date belongs to (46.5).
FIRST_STAGE = "p_identified"
ON_HOLD = "p_on_hold"

_settings = table("workspace_settings", column("id", Integer), column("partner_stage_settings", JSON), column("partner_funnel_config", JSONB))


async def stored(session: Any) -> tuple[Any, Any]:
    """The saved partner stages and funnel, or None for each that's never been saved."""
    row = (await session.execute(select(_settings.c.partner_stage_settings, _settings.c.partner_funnel_config).where(_settings.c.id == 1))).first()
    return (row.partner_stage_settings, row.partner_funnel_config) if row else (None, None)


async def ids(session: Any) -> set[str]:
    """The partner pipeline's stage ids, whichever workspace is asking."""
    saved, _funnel = await stored(session)
    rows = saved if isinstance(saved, list) and saved else DEFAULT_STAGES
    return {str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id")}


async def own_rules(session: Any, rules: list[Any], workspace: str) -> list[Any]:
    """One stage rules list serves both pipelines (spec 46.5): Partnerships gets its own stages' rules, Sales every other one."""
    partner = await ids(session)
    return [rule for rule in rules if (rule.value in partner) == (workspace == "partner")]
