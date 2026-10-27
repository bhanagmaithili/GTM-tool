from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import cohorts as cohort_view
from gtm.modules.analytics.facts import DealFact, deal_facts
from gtm.modules.analytics.forecast import forecast
from gtm.modules.analytics.movement import movement
from gtm.modules.analytics.outcomes import outcomes
from gtm.modules.analytics.risks import risks
from gtm.modules.analytics.schemas import Cohorts, Forecast, ForecastPeriod, Movement, Outcomes, Risks
from gtm.modules.analytics.vocabulary import Stages, load_stages, wanted_geographies
from gtm.modules.analytics.window import Window, analytics_settings, resolve, zone
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/analytics", tags=["analytics"])


@dataclass(frozen=True)
class Scope:
    window: Window
    reps: list[uuid.UUID]
    geographies: set[str]
    tz: str
    stages: Stages

    async def facts(self, session: AsyncSession) -> list[DealFact]:
        return await deal_facts(session, self.stages, reps=self.reps, geographies=self.geographies)


async def scope(
    session: DbSession,
    _actor: CurrentActor,
    window_days: Annotated[int, Query(ge=1, le=36500, description="The last N days, today included, in the workspace's time zone.")] = 7,
    from_date: date | None = None,
    to_date: date | None = None,
    rep_id: Annotated[list[uuid.UUID], Query(description="AEs: deals they own.")] = [],
    geography: Annotated[list[str], Query(description="America, Rest of the World or unassigned.")] = [],
) -> Scope:
    tz = zone(await analytics_settings(session))
    return Scope(resolve(window_days, from_date, to_date, tz), rep_id, wanted_geographies(geography), tz.key, await load_stages(session))


InScope = Annotated[Scope, Depends(scope)]


@router.get("/outcomes", response_model=Outcomes)
async def get_analytics_outcomes(session: DbSession, s: InScope) -> Outcomes:
    """New pipeline, wins, losses, win rate, cycle and won value: the period, the one before, by source and by AE."""
    return await outcomes(session, await s.facts(session), s.window, s.stages)


@router.get("/cohorts", response_model=Cohorts)
async def get_analytics_cohorts(session: DbSession, s: InScope, months: Annotated[int, Query(ge=2, le=12)] = 6) -> Cohorts:
    """Deals by the month they were created, followed to every stage they reached; the period filter doesn't apply."""
    return cohort_view.cohorts(await s.facts(session), s.stages, ZoneInfo(s.tz), months)


@router.get("/risks", response_model=Risks)
async def get_analytics_risks(session: DbSession, s: InScope) -> Risks:
    """Open deals flagged stuck, past their date, without one, untouched or pushed, each with its reasons."""
    return await risks(session, s.stages, reps=[str(r) for r in s.reps], geographies=s.geographies, tz=s.tz)


@router.get("/movement", response_model=Movement)
async def get_analytics_movement(session: DbSession, s: InScope) -> Movement:
    """What changed in the period: new, advanced, won, lost, pushed, and amounts raised or cut."""
    return await movement(session, await s.facts(session), s.window, s.stages)


@router.get("/forecast", response_model=Forecast)
async def get_analytics_forecast(
    session: DbSession,
    s: InScope,
    period: ForecastPeriod = "month",
    offset: Annotated[int, Query(ge=-12, le=12, description="0 is the current period, 1 the next, -1 the last.")] = 0,
) -> Forecast:
    """Won so far, then the open deals closing in a calendar week, month or quarter by forecast category, by AE and by stage."""
    return await forecast(session, await s.facts(session), s.stages, period=period, offset=offset,
                          reps=[str(r) for r in s.reps], geographies=s.geographies, tz=s.tz)  # fmt: skip
