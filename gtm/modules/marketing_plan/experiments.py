"""Experiments of a motion: create, change, list. Every write leaves a trail row per changed field and a Review log line on create and on a decision."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import trail
from gtm.modules.marketing_plan.experiments_models import ExperimentRecord
from gtm.modules.marketing_plan.conversion import Lead, _sales_side, _utc, landing_path_match
from gtm.modules.marketing_plan.experiments_schemas import ExperimentGroup, GroupCount, PlanExperiment
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

KIND = "experiment"
LANDING_MEASURE = "leads_by_landing_page"
FIELDS = ("name", "groups", "crm_measure", "hypothesis", "change", "channel_id", "starts_on", "ends_on", "metric", "result", "decision", "owner_user_id")
DECISION_WORDS = {"adopt": "Adopted", "drop": "Dropped", "extend": "Extended", "repeat": "To be repeated"}


def status_of(record: ExperimentRecord, today: date) -> str:
    if record.decision:
        return "decided"
    if record.starts_on and record.starts_on > today:
        return "planned"
    if record.ends_on and record.ends_on < today:
        return "ended"
    return "running" if record.starts_on else "planned"


async def _check(session: AsyncSession, motion: MotionRecord, values: dict[str, Any], record: ExperimentRecord | None = None) -> None:
    channel_id = values.get("channel_id")
    if channel_id and (channel := await session.get(ChannelRecord, channel_id)) is not None and channel.motion_id != motion.id:
        raise Unprocessable("That channel belongs to another motion.")
    if channel_id and await session.get(ChannelRecord, channel_id) is None:
        raise Unprocessable("That channel isn't in the plan.")
    measure = values.get("crm_measure")
    if measure and measure != LANDING_MEASURE:  # only the landing-page measure is computed for an experiment today: another one would show No source yet forever
        raise Unprocessable("Pick a measure from the list.")
    owner = values.get("owner_user_id")
    if owner and await session.get(UserRecord, owner) is None:
        raise Unprocessable("That owner isn't on the team.")
    starts = values.get("starts_on", record.starts_on if record else None)
    ends = values.get("ends_on", record.ends_on if record else None)
    if starts and ends and ends < starts:
        raise Unprocessable("An experiment can't end before it starts.")
    result = values.get("result", record.result if record else None)
    if values.get("decision") and not (result or "").strip():
        raise Unprocessable("Write down the result before deciding.")


async def crm_value(session: AsyncSession, record: ExperimentRecord, today: date) -> list[GroupCount] | None:
    """Leads per group, by landing page path, from the experiment's start to its end (or today). Test and Partnerships leads are never counted. None when it cannot be counted."""
    if record.crm_measure != LANDING_MEASURE or not record.groups or record.starts_on is None:
        return None
    since = _utc(datetime_of(record.starts_on))
    until = _utc(datetime_of(min(record.ends_on or today, today)) + timedelta(days=1))
    out = []
    for g in record.groups:
        group = ExperimentGroup(**g)
        n = await session.scalar(select(func.count()).select_from(Lead).where(Lead.received_at >= since, Lead.received_at < until, _sales_side(), landing_path_match(group.pattern))) or 0
        out.append(GroupCount(label=group.label, leads=int(n)))
    return out


def datetime_of(day: date):
    from datetime import datetime

    return datetime(day.year, day.month, day.day)


async def create(session: AsyncSession, motion: MotionRecord, by: uuid.UUID, values: dict[str, Any]) -> ExperimentRecord:
    await _check(session, motion, values)
    record = ExperimentRecord(motion_id=motion.id, **values)
    session.add(record)
    await session.flush()
    trail.created(session, by=by, motion_id=motion.id, kind=KIND, record_id=record.id, name=record.hypothesis[:200])
    trail.log(session, by=by, motion_id=motion.id, kind=KIND, text=f"Experiment started: {record.hypothesis[:200]}")
    return record


async def change(session: AsyncSession, motion: MotionRecord, record: ExperimentRecord, by: uuid.UUID, values: dict[str, Any]) -> None:
    await _check(session, motion, values, record)
    diffs = {field: (getattr(record, field), value) for field, value in values.items() if field in FIELDS}
    trail.changes(session, by=by, motion_id=motion.id, kind=KIND, record_id=record.id, action="decide" if values.get("decision") else "edit", diffs=diffs)
    if values.get("decision") and values["decision"] != record.decision:
        trail.log(session, by=by, motion_id=motion.id, kind=KIND, text=f"Experiment decided, {DECISION_WORDS[values['decision']]}: {record.hypothesis[:160]}. {(values.get('result') or record.result or '')[:200]}")
    for field, value in values.items():
        setattr(record, field, value)
    record.updated_at = utc_now_naive()


async def record_of(session: AsyncSession, experiment_id: uuid.UUID) -> tuple[MotionRecord, ExperimentRecord]:
    record = await session.get(ExperimentRecord, experiment_id)
    if record is None:
        raise NotFound("That experiment isn't in the plan.")
    return await session.get(MotionRecord, record.motion_id), record


async def listing(session: AsyncSession, motion: MotionRecord) -> list[PlanExperiment]:
    rows = (await session.scalars(select(ExperimentRecord).where(ExperimentRecord.motion_id == motion.id))).all()
    people = {u.id: PersonRef(id=u.id, name=u.name) for u in (await session.scalars(select(UserRecord))).all()}
    channels = {c.id: c.name for c in (await session.scalars(select(ChannelRecord).where(ChannelRecord.motion_id == motion.id))).all()}
    today = utc_now_naive().date()
    rows = sorted(rows, key=lambda r: (r.decision is not None, -(r.starts_on.toordinal() if r.starts_on else 0), r.created_at))  # open first, newest start first
    out = [
        PlanExperiment(id=r.id, motion_key=motion.key, channel_id=r.channel_id, channel=channels.get(r.channel_id), name=r.name, hypothesis=r.hypothesis, change=r.change, starts_on=r.starts_on, ends_on=r.ends_on,
                       metric=r.metric, groups=[ExperimentGroup(**g) for g in (r.groups or [])], crm_measure=r.crm_measure, crm_value=await crm_value(session, r, today), result=r.result, decision=r.decision, owner=people.get(r.owner_user_id) if r.owner_user_id else None, status=status_of(r, today),
                       created_at=r.created_at, updated_at=r.updated_at)
        for r in rows
    ]
    return out
