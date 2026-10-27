"""The workspace's deal stages and pipeline settings.

Read from the ``workspace_settings`` row the classic Settings page edits, with
the same defaults and clean-up rules (``app/services/deal_stages.py``,
``settings.py``, ``analytics_defaults.py``), so both apps always agree on the
stages, the funnel buckets, stall thresholds and stage probabilities.
"""
from __future__ import annotations

import colorsys
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import JSON, Integer, column, select, table
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_STAGES: list[dict[str, str]] = [
    {"id": "reprospect", "label": "REPROSPECT", "group": "active", "color": "#8b5cf6"},
    {"id": "demo_scheduled", "label": "DEMO SCHEDULED", "group": "active", "color": "#4f6ddf"},
    {"id": "demo_done", "label": "DEMO DONE", "group": "active", "color": "#1d4ed8"},
    {"id": "qualified_lead", "label": "QUALIFIED LEAD", "group": "active", "color": "#6d5efc"},
    {"id": "poc_agreed", "label": "POC AGREED", "group": "active", "color": "#0ea5e9"},
    {"id": "poc_wip", "label": "POC WIP", "group": "active", "color": "#06b6d4"},
    {"id": "poc_done", "label": "POC DONE", "group": "active", "color": "#14b8a6"},
    {"id": "commercial_negotiation", "label": "COMMERCIAL NEGOTIATION", "group": "active", "color": "#f59e0b"},
    {"id": "msa_review", "label": "WORKSHOP/MSA", "group": "active", "color": "#a855f7"},
    {"id": "closed_won", "label": "CLOSED WON", "group": "closed", "color": "#22c55e"},
    {"id": "backlog", "label": "BACKLOG", "group": "closed", "color": "#f97316"},
    {"id": "churned", "label": "CHURNED", "group": "closed", "color": "#ef4444"},
    {"id": "not_a_fit", "label": "NOT FIT", "group": "closed", "color": "#9ca3af"},
    {"id": "cold", "label": "COLD", "group": "closed", "color": "#94a3b8"},
    {"id": "closed_lost", "label": "CLOSED LOST", "group": "closed", "color": "#7c8da4"},
    {"id": "on_hold", "label": "ON HOLD - REVISIT LATER", "group": "closed", "color": "#7c3aed"},
    {"id": "nurture", "label": "NURTURE - FUTURE FIT", "group": "closed", "color": "#2dd4bf"},
    {"id": "closed", "label": "CLOSED", "group": "closed", "color": "#64748b"},
]
_BACKLOG = {"id": "backlog", "label": "BACKLOG", "group": "closed", "color": "#f97316"}

FUNNEL_KEYS = ("active", "inactive", "tofu", "mofu", "bofu")
SUMMARY_CARDS = (*FUNNEL_KEYS, "total")
DEFAULT_FUNNEL: dict[str, list[str]] = {
    "active": ["reprospect", "demo_scheduled", "demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done",
               "commercial_negotiation", "msa_review"],
    "inactive": ["closed_won", "churned", "not_a_fit", "cold", "closed_lost", "on_hold", "nurture", "closed"],
    "tofu": ["qualified_lead", "poc_agreed"],
    "mofu": ["poc_wip", "poc_done", "commercial_negotiation", "msa_review", "workshop"],
    "bofu": ["closed_won"],
}  # fmt: skip

# Business days a deal may sit in a stage before it counts as stalled.
DEFAULT_STALL_DAYS: dict[str, int] = {
    "demo_done": 7, "qualified_lead": 21, "poc_agreed": 10, "poc_wip": 14, "poc_done": 14,
    "commercial_negotiation": 21, "workshop": 21, "msa_review": 21,
}  # fmt: skip
DEFAULT_PROBABILITIES: dict[str, float] = {
    "reprospect": 0.0, "demo_scheduled": 0.0, "demo_done": 0.15, "qualified_lead": 0.20, "poc_agreed": 0.25,
    "poc_wip": 0.30, "poc_done": 0.33, "commercial_negotiation": 0.60, "workshop": 0.80, "msa_review": 0.80,
    "closed_won": 1.0,
}  # fmt: skip

_settings = table(
    "workspace_settings",
    column("id", Integer), column("deal_stage_settings", JSON), column("deal_funnel_config", JSONB),
    column("analytics_settings", JSON),
)  # fmt: skip


@dataclass(frozen=True)
class Stage:
    id: str
    label: str
    group: str
    hex: str

    @property
    def color(self) -> str:
        return tag_color(self.hex)


@dataclass(frozen=True)
class PipelineSettings:
    stages: list[Stage]
    funnel: dict[str, list[str]]
    visible_cards: list[str]
    stall_days: dict[str, int] = field(default_factory=dict)
    probabilities: dict[str, float] = field(default_factory=dict)

    @property
    def closed_ids(self) -> set[str]:
        return {stage.id for stage in self.stages if stage.group == "closed"}

    def label(self, stage_id: str | None) -> str:
        if not stage_id:
            return ""
        known = {stage.id: stage.label for stage in self.stages}
        return known.get(stage_id) or stage_id.replace("_", " ").title()

    def stall_threshold(self, stage_id: str) -> int | None:
        if stage_id in self.closed_ids:
            return None
        try:
            return int(self.stall_days[stage_id])
        except (KeyError, TypeError, ValueError):
            return None


def normalize_stages(value: Any) -> list[Stage]:
    """The classic ``normalize_deal_stage_settings``: dedupe, clean labels, keep Backlog."""
    if not isinstance(value, list) or not value:
        return [Stage(s["id"], s["label"], s["group"], s["color"]) for s in DEFAULT_STAGES]
    stages: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, dict):
            continue
        stage_id = str(raw.get("id") or "").strip()
        stage_id = "reprospect" if stage_id == "open" else stage_id
        if not stage_id or stage_id in seen:
            continue
        seen.add(stage_id)
        raw_label = str(raw.get("label") or stage_id).strip() or stage_id
        label = re.sub(r"^\d+\.", "", raw_label).strip() or raw_label
        group = "closed" if str(raw.get("group") or "active").strip().lower() == "closed" else "active"
        color = str(raw.get("color") or "#94a3b8").strip() or "#94a3b8"
        stages.append({"id": stage_id, "label": label, "group": group, "color": color})
    if not stages:
        return normalize_stages(None)
    ids = [stage["id"] for stage in stages]
    if "backlog" not in ids:
        if "closed_won" in ids:
            stages.insert(ids.index("closed_won") + 1, dict(_BACKLOG))
        elif "churned" in ids:
            stages.insert(ids.index("churned"), dict(_BACKLOG))
        else:
            stages.append(dict(_BACKLOG))
    return [Stage(s["id"], s["label"], s["group"], s["color"]) for s in stages]


def normalize_funnel(config: Any, stage_ids: list[str]) -> tuple[dict[str, list[str]], list[str]]:
    """The classic summary-settings rules: buckets keep configured stages only, else the defaults."""
    raw = config if isinstance(config, dict) else {}
    allowed = set(stage_ids)
    funnel = {}
    for key in FUNNEL_KEYS:
        chosen = [stage for stage in raw.get(key, DEFAULT_FUNNEL[key]) or [] if stage in allowed]
        funnel[key] = chosen or [stage for stage in DEFAULT_FUNNEL[key] if stage in allowed]
    cards = raw.get("visible_cards")
    visible = [card for card in cards if card in SUMMARY_CARDS] if isinstance(cards, list) else []
    return funnel, visible or list(SUMMARY_CARDS)


async def load(session: AsyncSession) -> PipelineSettings:
    row = (await session.execute(select(_settings).where(_settings.c.id == 1))).first()
    stages = normalize_stages(row.deal_stage_settings if row else None)
    funnel, visible = normalize_funnel(row.deal_funnel_config if row else None, [stage.id for stage in stages])
    analytics = row.analytics_settings if row and isinstance(row.analytics_settings, dict) else {}
    stall = analytics.get("stuck_thresholds_days") or DEFAULT_STALL_DAYS
    probabilities = {**DEFAULT_PROBABILITIES, **(analytics.get("stage_probabilities") or {})}
    return PipelineSettings(stages, funnel, visible, dict(stall), probabilities)


def tag_color(hex_color: str) -> str:
    """The design-system tag colour nearest a stage's configured hex colour."""
    match = re.fullmatch(r"#?([0-9a-fA-F]{6})", hex_color.strip())
    if not match:
        return "gray"
    r, g, b = (int(match.group(1)[i : i + 2], 16) / 255 for i in (0, 2, 4))
    hue, lightness, saturation = colorsys.rgb_to_hls(r, g, b)
    if saturation < 0.25 or lightness < 0.12:
        return "gray"
    degrees = hue * 360
    for upper, name in ((15, "red"), (35, "orange"), (65, "amber"), (160, "green"), (195, "teal"), (250, "blue"),
                        (290, "purple"), (345, "pink")):  # fmt: skip
        if degrees < upper:
            return name
    return "red"
