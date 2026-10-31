"""Settings → Migration (spec 31.11): where each job stands, and the few things a person decides."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration import journal
from gtm.modules.migration.models import MigrationBatchRecord, MigrationChangeRecord, MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.schemas import BatchView, JobView, MigrationOverview, MigrationSettingsChange, SnapshotConfirm
from gtm.modules.migration.vocabulary import DONE, JOBS, M0, M1, NOT_STARTED, PAUSED_BUDGET, RUNNING, STOPPED, STUDIO_STARTERS
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_j = MigrationJobRecord
_b = MigrationBatchRecord
_SHOWN_BATCHES = 50
_COUNTED = (("companies", "companies"), ("contacts", "contacts"), ("deals", "deals"), ("activities", "activities"))


def _admin(actor: Actor) -> None:
    if not actor.is_admin or actor.impersonated_by:
        raise Forbidden("Only an admin can run the migration.")


async def settings_of(session: AsyncSession) -> MigrationSettingsRecord:
    row = await session.get(MigrationSettingsRecord, 1)
    if row is None:
        row = MigrationSettingsRecord(id=1)
        session.add(row)
        await session.flush()
    return row


async def _person(session: AsyncSession, user_id: uuid.UUID | None) -> PersonRef | None:
    user = await session.get(UserRecord, user_id) if user_id else None
    return PersonRef(id=user.id, name=user.name) if user else None


async def overview(session: AsyncSession, actor: Actor) -> MigrationOverview:
    _admin(actor)
    row = await settings_of(session)
    jobs = {job.key: job for job in (await session.scalars(select(_j))).all()}
    views = []
    for info in JOBS:
        job = jobs[info.key]
        views.append(JobView(
            key=info.key, label=info.label, what=info.what, needs=list(info.needs), studio=info.studio, status=job.status, counts=job.counts or {}, report=job.report or {}, credits=job.credits or {}, stop_reason=job.stop_reason, started_at=job.started_at, finished_at=job.finished_at,
            can_stop=job.status in (RUNNING, PAUSED_BUDGET), can_resume=job.status == STOPPED,
        ))  # fmt: skip
    batches = (await session.execute(
        select(_b, func.count(MigrationChangeRecord.id)).outerjoin(MigrationChangeRecord, MigrationChangeRecord.batch_id == _b.id).group_by(_b.id).order_by(_b.created_at.desc()).limit(_SHOWN_BATCHES)
    )).all()  # fmt: skip
    batch_views = [BatchView(id=batch.id, job_key=batch.job_key, label=batch.label, status=batch.status, counts=batch.counts or {}, changes=changes, by=await _person(session, batch.created_by_id), created_at=batch.created_at, undone_at=batch.undone_at) for batch, changes in batches]
    return MigrationOverview(
        jobs=views, batches=batch_views, snapshot_confirmed_at=row.snapshot_confirmed_at, snapshot_confirmed_by=await _person(session, row.snapshot_confirmed_by), snapshot_note=row.snapshot_note, studio_started_at=row.studio_started_at, can_start_studio=actor.email.lower() in STUDIO_STARTERS and row.studio_started_at is None,
        merge_stop_percent=row.merge_stop_percent, merge_stop_group=row.merge_stop_group, drafts_per_rep_per_day=row.drafts_per_rep_per_day,
    )  # fmt: skip


async def confirm_snapshot(session: AsyncSession, actor: Actor, body: SnapshotConfirm, now: datetime) -> MigrationOverview:
    """The gate on everything else: M0 records the counts, and from here the CRM-only jobs run by themselves."""
    _admin(actor)
    row = await settings_of(session)
    if row.snapshot_confirmed_at is not None:
        raise Conflict("The snapshot's already been confirmed.")
    row.snapshot_confirmed_at, row.snapshot_confirmed_by, row.snapshot_note, row.updated_at = now, actor.user_id, body.note.strip(), now
    counts = {label: await session.scalar(text(f"SELECT count(*) FROM {table}")) for label, table in _COUNTED}  # noqa: S608
    first = await session.get(_j, M0, with_for_update=True)
    first.status, first.counts, first.started_at, first.finished_at, first.updated_at = DONE, counts, now, now, now
    second = await session.get(_j, M1, with_for_update=True)
    second.status, second.started_at, second.finished_at, second.updated_at = DONE, now, now, now
    await session.commit()
    return await overview(session, actor)


async def start_studio(session: AsyncSession, actor: Actor, now: datetime) -> MigrationOverview:
    _admin(actor)
    if actor.email.lower() not in STUDIO_STARTERS:
        raise Forbidden("Only Rakesh can start the Studio runs.")
    row = await settings_of(session)
    if row.snapshot_confirmed_at is None:
        raise Conflict("Confirm the snapshot first.")
    if row.studio_started_at is None:
        row.studio_started_at, row.studio_started_by, row.updated_at = now, actor.user_id, now
    await session.commit()
    return await overview(session, actor)


async def stop(session: AsyncSession, actor: Actor, key: str, now: datetime) -> MigrationOverview:
    _admin(actor)
    job = await session.get(_j, key, with_for_update=True)
    if job is None:
        raise NotFound("There's no such job.")
    if job.status not in (RUNNING, PAUSED_BUDGET):
        raise Conflict("It isn't running.")
    job.status, job.stop_reason, job.updated_at = STOPPED, f"Stopped by {actor.name}.", now
    await session.commit()
    return await overview(session, actor)


async def resume(session: AsyncSession, actor: Actor, key: str, now: datetime) -> MigrationOverview:
    _admin(actor)
    job = await session.get(_j, key, with_for_update=True)
    if job is None:
        raise NotFound("There's no such job.")
    if job.status != STOPPED:
        raise Conflict("It isn't stopped.")
    job.status, job.stop_reason, job.updated_at = RUNNING if job.started_at else NOT_STARTED, None, now
    await session.commit()
    return await overview(session, actor)


async def undo_batch(session: AsyncSession, actor: Actor, batch_id: uuid.UUID, now: datetime) -> MigrationOverview:
    _admin(actor)
    await journal.undo(session, batch_id, actor.user_id, now)
    await session.commit()
    return await overview(session, actor)


async def change_settings(session: AsyncSession, actor: Actor, body: MigrationSettingsChange, now: datetime) -> MigrationOverview:
    _admin(actor)
    row = await settings_of(session)
    for name, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(row, name, value)
    row.updated_at = now
    await session.commit()
    return await overview(session, actor)
