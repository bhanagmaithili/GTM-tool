"""S3 Measure: the days after posting per kind of piece (admins edit; Marketing reads). 0 turns the Measure task off for that kind. Changing it affects tasks not yet made, never the ones already made."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from gtm.modules.content_sequences import measure_tasks, service
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable

router = APIRouter(tags=["content"])  # included by gtm.modules.content_sequences.api, before its /{sequence_id} routes
LABELS = {"post": "Post", "founder_post": "Founder post", "newsletter": "Newsletter", "article": "Article", "page": "Page", "comparison_page": "Comparison page", "case_study": "Case study", "listing": "Directory listing"}


class MeasureDay(BaseModel):
    kind: str
    label: str
    days: int = Field(description="Days after the piece is posted that its Measure task is made; 0 = no Measure task for this kind.")
    default_days: int
    changed: bool


class MeasureDays(BaseModel):
    kinds: list[MeasureDay]


class MeasureDaysChange(BaseModel):
    days: dict[str, int] = Field(description="Kind -> days (0 to 365). Only the kinds sent change.")


async def _view(session: DbSession) -> MeasureDays:
    now = await measure_tasks.kind_days(session)
    return MeasureDays(kinds=[MeasureDay(kind=k, label=LABELS[k], days=now[k], default_days=d, changed=now[k] != d) for k, d in measure_tasks.DEFAULT_DAYS.items()])


@router.get("/measure-days", response_model=MeasureDays)
async def get_measure_days(session: DbSession, actor: CurrentActor) -> MeasureDays:
    service.require_marketing(actor)
    return await _view(session)


@router.put("/measure-days", response_model=MeasureDays)
async def put_measure_days(body: MeasureDaysChange, session: DbSession, actor: CurrentActor) -> MeasureDays:
    """Admins only. Only the kinds sent change; a kind put back to its built-in default is simply not stored."""
    service.require_marketing(actor)
    service.need(actor.is_admin, "Only an admin changes these settings.")
    for kind, days in body.days.items():
        if kind not in measure_tasks.DEFAULT_DAYS:
            raise Unprocessable(f"'{kind}' isn't a kind of piece that gets a Measure task.")
        if not 0 <= days <= 365:
            raise Unprocessable("Days after posting is from 0 to 365.")
    row = await load_settings(session)
    stored = dict((row.event_sweeps or {}).get(measure_tasks.DAYS_KEY) or {})
    for kind, days in body.days.items():
        if days == measure_tasks.DEFAULT_DAYS[kind]:
            stored.pop(kind, None)
        else:
            stored[kind] = days
    row.event_sweeps = {**(row.event_sweeps or {}), measure_tasks.DAYS_KEY: stored}
    await session.commit()
    return await _view(session)
