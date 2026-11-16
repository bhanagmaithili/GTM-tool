"""Experiments of a motion: create, change, list. Every write leaves a trail row per changed field and a Review log line on create and on a decision."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import experiment_measures, trail
from gtm.modules.marketing_plan.experiments_models import ExperimentRecord
from gtm.modules.marketing_plan.experiments_schemas import PlanExperiment
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

KIND = "experiment"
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
    owner = values.get("owner_user_id")
    if owner and await session.get(UserRecord, owner) is None:
        raise Unprocessable("That owner isn't on the team.")
    if values.get("crm_measure") and values["crm_measure"] not in experiment_measures.READERS:
        raise Unprocessable(f"Unknown CRM measure. Choose one of: {', '.join(experiment_measures.READERS)}.")
    starts = values.get("starts_on", record.starts_on if record else None)
    ends = values.get("ends_on", record.ends_on if record else None)
    if starts and ends and ends < starts:
        raise Unprocessable("An experiment can't end before it starts.")
    result = values.get("result", record.result if record else None)
    if values.get("decision") and not (result or "").strip():
        raise Unprocessable("Write down the result before deciding.")


def _plain(values: dict[str, Any]) -> dict[str, Any]:
    """Groups arrive as models or dicts; store plain JSON, and an empty name or list as null."""
    out = dict(values)
    if out.get("groups") is not None:
        out["groups"] = [g.model_dump() if hasattr(g, "model_dump") else dict(g) for g in out["groups"]] or None
    if "name" in out and out["name"] is not None:
        out["name"] = out["name"].strip() or None
    return out


async def create(session: AsyncSession, motion: MotionRecord, by: uuid.UUID, values: dict[str, Any]) -> ExperimentRecord:
    await _check(session, motion, values)
    values = _plain(values)
    record = ExperimentRecord(motion_id=motion.id, **values)
    session.add(record)
    await session.flush()
    trail.created(session, by=by, motion_id=motion.id, kind=KIND, record_id=record.id, name=(record.name or record.hypothesis)[:200])
    trail.log(session, by=by, motion_id=motion.id, kind=KIND, text=f"Experiment started: {(record.name or record.hypothesis)[:200]}")
    return record


async def change(session: AsyncSession, motion: MotionRecord, record: ExperimentRecord, by: uuid.UUID, values: dict[str, Any]) -> None:
    values = _plain(values)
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
    return [
        PlanExperiment(name=r.name, groups=r.groups, crm_measure=r.crm_measure, group_values=await experiment_measures.group_values(session, r), id=r.id, motion_key=motion.key, channel_id=r.channel_id, channel=channels.get(r.channel_id), hypothesis=r.hypothesis, change=r.change, starts_on=r.starts_on, ends_on=r.ends_on,
                       metric=r.metric, result=r.result, decision=r.decision, owner=people.get(r.owner_user_id) if r.owner_user_id else None, status=status_of(r, today),
                       created_at=r.created_at, updated_at=r.updated_at)
        for r in rows
    ]
