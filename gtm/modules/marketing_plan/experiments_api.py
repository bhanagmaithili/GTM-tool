"""The Control panel's experiments (CP1e). Marketing admins only; each write commits once and leaves its trail. Nothing here sends anything."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.marketing_plan import edit, experiments
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.experiments_schemas import ExperimentBody, ExperimentChange, PlanExperiment
from gtm.platform.db import DbSession

router = APIRouter(tags=["marketing control panel"])


async def _one(session, motion, experiment_id: uuid.UUID) -> PlanExperiment:
    return next(e for e in await experiments.listing(session, motion) if e.id == experiment_id)


@router.get("/motions/{key}/experiments", response_model=list[PlanExperiment])
async def control_experiments(key: str, session: DbSession, actor: MarketingAdmin) -> list[PlanExperiment]:
    """The motion's experiments: open ones first, then decided ones."""
    return await experiments.listing(session, await edit.motion_of(session, key))


@router.post("/motions/{key}/experiments", response_model=PlanExperiment, status_code=201)
async def control_add_experiment(key: str, body: ExperimentBody, session: DbSession, actor: MarketingAdmin) -> PlanExperiment:
    """Write down a hypothesis, the change, the dates, the metric and the owner."""
    motion = await edit.motion_of(session, key)
    record = await experiments.create(session, motion, actor.user_id, body.model_dump())
    await session.commit()
    return await _one(session, motion, record.id)


@router.patch("/experiments/{experiment_id}", response_model=PlanExperiment)
async def control_change_experiment(experiment_id: uuid.UUID, body: ExperimentChange, session: DbSession, actor: MarketingAdmin) -> PlanExperiment:
    """Edit it, record the result, or decide (adopt, drop, extend, repeat: needs a result). Only the fields sent change."""
    motion, record = await experiments.record_of(session, experiment_id)
    await experiments.change(session, motion, record, actor.user_id, body.model_dump(exclude_unset=True))
    await session.commit()
    return await _one(session, motion, record.id)
