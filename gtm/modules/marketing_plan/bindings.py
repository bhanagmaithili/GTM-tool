"""What numbers are bound to each channel: the one place the grid and the Standard both read, so they can never disagree.

Per channel: numbers entered or imported against it, site-level rows mapped to it by rule (metric_map), the Google sync's per-page numbers for its pages, the syncs of the connected tools its tool text names,
and the CRM's own counts for a channel whose tool is the CRM (own_records). Read only; grouped reads (one per source), never one per channel.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import evidence, gates, metric_map, own_records, program_match, shared
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.schemas import PlanChannelRow


@dataclass
class Numbers:
    entered: list[MetricValueRecord] = field(default_factory=list)  # typed or imported against this channel
    mapped: list[tuple[MetricValueRecord, metric_map.Rule]] = field(default_factory=list)  # site-level rows a rule maps here
    google: tuple | None = None  # (pages, latest week start, when synced): the Google sync's per-page numbers
    syncs: list[tuple[str, tuple]] = field(default_factory=list)  # (the tool as named, (enabled, last synced, status)) for connected tools that have synced
    own: list[own_records.Line] = field(default_factory=list)  # the CRM's own counts for it

    @property
    def ev(self) -> list[tuple[MetricValueRecord, metric_map.Rule | None]]:
        return sorted([(m, None) for m in self.entered] + list(self.mapped), key=lambda t: t[0].as_of, reverse=True)

    @property
    def any(self) -> bool:
        return bool(self.entered or self.mapped or self.google or self.syncs or self.own)


async def load(session: AsyncSession, rows: list[PlanChannelRow]) -> dict[uuid.UUID, Numbers]:
    out = {r.id: Numbers() for r in rows}
    if not rows:
        return out
    synced = await shared.memo(session, "syncs", gates.syncs)
    google = await evidence.measured(session)
    by_loose = [(program_match.channel_key(r.name, loose=True), r) for r in rows]
    latest: dict[str, MetricValueRecord] = {}
    for m in (await session.scalars(select(MetricValueRecord).distinct(MetricValueRecord.channel_id, MetricValueRecord.metric_key).order_by(
            MetricValueRecord.channel_id, MetricValueRecord.metric_key, MetricValueRecord.as_of.desc(), MetricValueRecord.created_at.desc()))).all():  # the latest row per channel and key, chosen in the query
        latest[f"{m.channel_id}:{m.metric_key}"] = m
    for m in latest.values():
        if m.channel_id is not None:
            if m.channel_id in out:
                out[m.channel_id].entered.append(m)
            continue
        rule = metric_map.rule_for(m.metric_key)
        target = next((r for k, r in by_loose if rule and k.startswith(rule.channel)), None) if rule else None
        if target is not None:
            out[target.id].mapped.append((m, rule))
    cache: dict = {}
    for key, r in by_loose:
        n = out[r.id]
        n.google = google.get(evidence.plain(r.name))
        n.syncs = [(gates.DISPLAY.get(needle, needle.title()), synced[k]) for needle, k in gates.tool_matches(r.tool) if k in synced and synced[k][0] and synced[k][1]]
        n.own = await own_records.lines_for(session, key, cache)
    return out


def latest_at(n: Numbers) -> datetime | None:
    """The newest period any bound number is for."""
    stamps = [m.as_of for m in n.entered] + [m.as_of for m, _ in n.mapped] + ([datetime(n.google[1].year, n.google[1].month, n.google[1].day)] if n.google else []) + [sy[1].replace(tzinfo=None) for _, sy in n.syncs]
    return max(stamps) if stamps else None
