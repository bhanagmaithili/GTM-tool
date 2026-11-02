"""MEDDPICC that hasn't kept up with its deal: a meeting, an email from them or a stage move since anyone last looked at it. My day's row and the alert read the same list."""
from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.vocabulary import FIRST_DEAL_STAGE, NO_MOMENTUM_STAGES
from gtm.modules.deals import meddpicc
from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.vocabulary import MEDDPICC_FIELDS
from gtm.modules.engagement import service as engagement
from gtm.modules.engagement.schemas import EngagementBrief
from gtm.platform.picklists import options

MY_DAY_DAYS = 14  # Past this there's nothing fresh to write down, and the deal's tag already says it's gone quiet.
REVIEWED_KEY = "meddpicc_reviewed_at"  # A rep changed a level, or said there's nothing new. Not evidence, so a green's 30 days don't restart.


@dataclass(frozen=True)
class Behind:
    deal: DealRecord
    stage_label: str
    happened: str
    at: datetime
    looked_at: datetime | None
    gaps: list[str]


def last_looked(qualification: Any) -> datetime | None:
    """When evidence was last written, a level changed or someone said there's nothing new. The old auto-fill stamps nothing, so it doesn't count."""
    data = qualification if isinstance(qualification, dict) else {}
    stamps = [meddpicc.evidence_updated_at(detail) for detail in meddpicc.details(data).values()]
    stamps.append(meddpicc.evidence_updated_at({"updated_at": data.get(REVIEWED_KEY)}))
    return max((stamp for stamp in stamps if stamp), default=None)


def gaps_of(qualification: Any, stage: str, order: list[str], rules: Mapping[str, Mapping[str, Any]], now: datetime) -> list[str]:
    """What's still weak, most wanted first: what this stage and those before it ask for with no evidence yet, then what's not started, then what's not confirmed."""
    reached = order[: order.index(stage) + 1] if stage in order else [stage]
    asked = {name for name in MEDDPICC_FIELDS if any(rules.get(step, {}).get(f"gate_{name}") for step in reached)}
    flags = meddpicc.flag_matrix(qualification, now=now)["flags"]
    notes = meddpicc.details(qualification)
    weak = [name for name in MEDDPICC_FIELDS if flags[name] != "green"]
    return [meddpicc.LABELS[name] for name in sorted(weak, key=lambda name: (name not in asked or meddpicc.has_evidence(notes.get(name)), flags[name] != "red"))]


async def behind(session: AsyncSession, deals: Iterable[DealRecord], now: datetime, since: datetime, briefs: Mapping[uuid.UUID, EngagementBrief | None] | None = None) -> list[Behind]:
    """The deals past Demo scheduled where something happened after ``since`` that nobody has looked at MEDDPICC for, latest first. ``briefs`` saves reading the engagement again."""
    pipeline = await pipeline_settings.load(session)
    rules = {option.value: option.flags for option in await options(session, "deal", "stage_rules")}
    order = [stage.id for stage in pipeline.stages]
    skipped = pipeline.closed_ids | {*NO_MOMENTUM_STAGES, FIRST_DEAL_STAGE}
    watched = [deal for deal in deals if deal.stage not in skipped and deal.pipeline_type == "deal" and deal.deleted_at is None]
    if briefs is None:
        briefs = {deal_id: brief for deal_id, (_, brief) in (await engagement.board(session, [deal.id for deal in watched], now)).items()}
    found = []
    for deal in watched:
        brief = briefs.get(deal.id)
        moved = f"Moved to {pipeline.label(deal.stage)}"
        events = [(brief.last_client.at.replace(tzinfo=None), brief.last_client.label)] if brief and brief.last_client else []
        events += [(deal.stage_entered_at, moved)] if deal.stage_entered_at else []
        if not events:
            continue
        at, happened = max(events, key=lambda event: event[0])
        looked_at = last_looked(deal.qualification)
        if at < since or (looked_at and looked_at >= at):
            continue
        gaps = gaps_of(deal.qualification, deal.stage, order, rules, now)
        if gaps:
            found.append(Behind(deal, pipeline.label(deal.stage), happened, at, looked_at, gaps))
    return sorted(found, key=lambda row: row.at, reverse=True)


async def behind_on_all(session: AsyncSession, now: datetime, since: datetime) -> list[Behind]:
    deals = (await session.scalars(select(DealRecord).where(DealRecord.deleted_at.is_(None), DealRecord.assigned_to_id.is_not(None)))).all()
    return await behind(session, deals, now, since)
