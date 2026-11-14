"""The deals most likely to close, ranked by how each is actually going (Weekly Sales Review, section 3; Rakesh 14 Nov).

Nothing here is collected for the purpose: every signal is already on the deal. Stage (later is stronger), the engagement state and trend and each side's
last touch (``engagement.service.board``), the daily watch's momentum, risk flags and the meeting assessment (``deal_cycle_state``) and the MEDDPICC
forecast category. The weights below are judgements, in one place, and every row carries the reasons that put it where it is, so a ranking can be argued
with in the meeting. POC work in progress, POC done, commercial negotiation and workshop/MSA are always listed.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import column, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.journey_tables import users
from gtm.modules.analytics.vocabulary import Stages
from gtm.modules.deals import meddpicc
from gtm.modules.deals.models import DealRecord
from gtm.modules.engagement import service as engagement
from gtm.modules.salesreview.schemas import LikelyDeal
from gtm.platform.schemas import PersonRef

cycle_state = table("deal_cycle_state", column("deal_id", UUID), column("momentum"), column("watch_flags", JSONB), column("assessment", JSONB))
ALWAYS = ("poc_wip", "poc_done", "commercial_negotiation", "msa_review", "workshop")
# Points. Stage is worth up to STAGE_MAX across the open stages; the rest add or take away.
STAGE_MAX = 8.0
STATE = {"engaged": 3.0, "waiting_on_us": 2.0, "chasing": 0.0, "not_started": -1.0, "cooling": -1.0, "gone_quiet": -3.0}
TREND = {"up": 1.0, "steady": 0.0, "down": -1.0}
FORECAST = {"commit": 3.0, "best_case": 1.0, "pipeline": 0.0}
MOMENTUM = {"on_track": 1.0, "slowing": 0.0, "stalled": -2.0}
SENTIMENT = {"positive": 1.0, "neutral": 0.0, "negative": -2.0}
FLAG_EACH, FLAG_MAX = -1.0, -3.0
# A stage that isn't always listed enters the list at this score or more.
ENTRY_SCORE = 6.0


def _recency(days: float | None) -> tuple[float, str]:
    if days is None:
        return -1.0, "the client has never answered"
    if days <= 7:
        return 2.0, f"the client was in touch {int(days)} days ago"
    if days <= 14:
        return 1.0, f"the client was in touch {int(days)} days ago"
    if days > 30:
        return -1.0, f"nothing from the client in {int(days)} days"
    return 0.0, ""


def _sentiment(assessment: Any) -> str | None:
    value = assessment.get("sentiment") if isinstance(assessment, dict) else None
    value = (value if isinstance(value, str) else (value or {}).get("overall") if isinstance(value, dict) else None) or ""
    return value.strip().lower() if value.strip().lower() in SENTIMENT else None


def score_of(stage_points: float, state: str, trend: str | None, client_days: float | None, forecast: str | None, momentum: str | None, flags: list[str], sentiment: str | None) -> tuple[float, list[str]]:
    """The score and the reasons, strongest first."""
    parts: list[tuple[float, str]] = [(stage_points, "stage")]
    parts.append((STATE.get(state, 0.0), f"engagement: {state.replace('_', ' ')}"))
    if trend:
        parts.append((TREND.get(trend, 0.0), f"engagement trend {trend}"))
    points, said = _recency(client_days)
    parts.append((points, said))
    if forecast:
        parts.append((FORECAST.get(forecast, 0.0), f"MEDDPICC says {forecast.replace('_', ' ')}"))
    if momentum:
        parts.append((MOMENTUM.get(momentum, 0.0), f"momentum {momentum.replace('_', ' ')}"))
    if sentiment:
        parts.append((SENTIMENT[sentiment], f"{sentiment} on the last meeting"))
    if flags:
        parts.append((max(FLAG_MAX, FLAG_EACH * len(flags)), f"{len(flags)} risk flag{'s' if len(flags) != 1 else ''}"))
    reasons = [f"{'+' if points >= 0 else ''}{points:g} {why}" for points, why in sorted(parts, key=lambda part: -abs(part[0])) if why and points != 0]
    return round(sum(points for points, _ in parts), 1), reasons


async def likely(session: AsyncSession, facts: list[DealFact], stages: Stages, now: datetime) -> list[LikelyDeal]:
    open_deals = [fact for fact in facts if fact.stage in stages.open and fact.stage in stages.qualified]
    if not open_deals:
        return []
    ids = [fact.id for fact in open_deals]
    board = await engagement.board(session, ids, now)
    state = {row.deal_id: row for row in (await session.execute(select(cycle_state).where(cycle_state.c.deal_id.in_(ids)))).all()}
    quals = dict((await session.execute(select(DealRecord.id, DealRecord.qualification).where(DealRecord.id.in_(ids)))).all())
    names = dict((await session.execute(select(users.c.id, users.c.name))).all())
    top = max(len(stages.order) - 1, 1)
    out: list[LikelyDeal] = []
    for fact in open_deals:
        summary, brief = board[fact.id]
        row = state.get(fact.id)
        always = fact.stage in ALWAYS
        forecast = meddpicc.flag_matrix(quals.get(fact.id), now=now)["forecast_category"] if quals.get(fact.id) else None
        flags = [str(flag) for flag in (row.watch_flags if row is not None and isinstance(row.watch_flags, list) else [])]
        client_days = (now - summary.last_client.at).total_seconds() / 86400 if summary.last_client else None
        points, reasons = score_of(STAGE_MAX * max(stages.rank(fact.stage), 0) / top, summary.state, summary.momentum, client_days, forecast,
                                   row.momentum if row is not None else None, flags, _sentiment(row.assessment if row is not None else None))  # fmt: skip
        if not always and points < ENTRY_SCORE:
            continue
        out.append(LikelyDeal(
            id=fact.id, name=fact.name, ae=PersonRef(id=fact.owner_id, name=names.get(fact.owner_id) or "AE") if fact.owner_id else None, value=fact.value, currency=fact.currency,
            stage=fact.stage, stage_label=stages.label(fact.stage), days_in_stage=int((now - fact.stage_entered_at).total_seconds() // 86400) if fact.stage_entered_at else None,
            state=summary.state, state_label=summary.label, trend=summary.momentum, last_rep_at=brief.last_rep.at.isoformat() if brief.last_rep else None,
            last_client_at=brief.last_client.at.isoformat() if brief.last_client else None, close_date=fact.real_close_date or fact.close_date, forecast=forecast,
            momentum=row.momentum if row is not None else None, flags=flags, sentiment=_sentiment(row.assessment if row is not None else None), score=points, reasons=reasons, always=always,
        ))  # fmt: skip
    out.sort(key=lambda deal: (-deal.score, -(deal.value or 0), deal.name.lower()))
    return out
