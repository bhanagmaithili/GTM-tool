"""Running M2 to M5 in order, each with its dry run first and no human check between (spec 31.1). The only gate is the snapshot.

A tick holds a lease so two never overlap, stops at its time budget and picks up on the next one, so nothing here depends on one long run. It keeps renewing the lease while it works: a worker that dies mid-tick lets it lapse within minutes, and the next tick carries on from where that one got to.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_workspace import Workspace
from gtm.modules.migration import dedupe, eligibility, existing_import, history, history_fields, journal, linkedin, monday_drafts, older_review, studio_jobs
from gtm.modules.migration.matching import load_people
from gtm.modules.migration.models import MigrationBatchRecord, MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.vocabulary import DONE, DRY_RUN_DONE, M2, M2B, M3, M4, M5, NOT_STARTED, RUNNING, SHEETS_DUE, SHEETS_LAST, STOPPED

logger = logging.getLogger(__name__)
# Short enough that someone who's just clicked Read folder isn't waiting behind a long M3, M4 or M9. They all pick up where they stopped.
BUDGET_SECONDS = 300
LEASE = timedelta(minutes=5)
RENEW_SECONDS = 60
_MERGES_PER_COMMIT = 25
_FIELD_STAGES = (history.LEADS, history.EMAILS, history.LINK, history.FIELDS)
MAX_READ_ERRORS = 5
_j = MigrationJobRecord
_s = MigrationSettingsRecord


def first_pass_over(state: MigrationSettingsRecord, now: datetime) -> bool:
    return state.sheets_in_at is not None or now >= SHEETS_DUE


async def _lease(session: AsyncSession, now: datetime) -> bool:
    taken = await session.execute(
        update(_s).where(_s.id == 1, _s.snapshot_confirmed_at.is_not(None), (_s.tick_until.is_(None)) | (_s.tick_until < now)).values(tick_until=now + LEASE, last_tick_at=now)
    )  # fmt: skip
    await session.commit()
    return bool(taken.rowcount)


async def _keep_lease(sessions: Any, now: datetime) -> None:
    """Its own session, as the job's transaction can be open for as long as a big file takes."""
    started = time.monotonic()
    while True:
        await asyncio.sleep(RENEW_SECONDS)
        at = now + timedelta(seconds=time.monotonic() - started)
        try:
            async with sessions() as session:
                await session.execute(update(_s).where(_s.id == 1).values(tick_until=at + LEASE, last_tick_at=at))
                await session.commit()
        except SQLAlchemyError as error:
            logger.warning("Renewing the migration lease failed: %s", type(error).__name__)


async def _job(session: AsyncSession, key: str) -> MigrationJobRecord:
    return await session.get(_j, key, populate_existing=True)


def _count(job: MigrationJobRecord, **values: Any) -> None:
    job.counts = {**(job.counts or {}), **values}


def _stop(job: MigrationJobRecord, reason: str, now: datetime) -> None:
    job.status, job.stop_reason, job.updated_at = STOPPED, reason, now


def _begin(job: MigrationJobRecord, now: datetime) -> None:
    job.status, job.started_at, job.updated_at = RUNNING, job.started_at or now, now


def _finish(job: MigrationJobRecord, now: datetime) -> None:
    job.status, job.finished_at, job.updated_at = DONE, now, now


async def _batch(session: AsyncSession, job: MigrationJobRecord, label: str, now: datetime) -> MigrationBatchRecord:
    """A job's work so far stays one batch, so one Undo takes it all back, unless that batch has been undone already."""
    cursor = dict(job.cursor or {})
    batch = await session.get(MigrationBatchRecord, cursor["batch"]) if cursor.get("batch") else None
    if batch is None or batch.status == "undone":
        batch = await journal.open_batch(session, job.key, label, None, now)
        job.cursor = {**cursor, "batch": str(batch.id)}
    return batch


async def run_sheets_job(session: AsyncSession, now: datetime) -> None:
    """Sheets can come until Sunday noon. After that M2 is done, though a late one can still be imported."""
    job = await _job(session, M2)
    if job.status in (NOT_STARTED, RUNNING) and now >= SHEETS_LAST:
        _finish(job, now)
        await session.commit()


async def run_dedupe(session: AsyncSession, state: MigrationSettingsRecord, now: datetime, deadline: float) -> None:
    job = await _job(session, M3)
    if job.status not in (NOT_STARTED, DRY_RUN_DONE, RUNNING) or not first_pass_over(state, now):
        return
    plan = dedupe.plan_from(await load_people(session))
    if job.status != RUNNING:
        job.report, job.status, job.updated_at = plan.report(), DRY_RUN_DONE, now
        reason = plan.stop_reason(state.merge_stop_percent, state.merge_stop_group, cross_domain=state.merge_stop_cross_domain)
        if reason:
            _stop(job, reason, now)
            await session.commit()
            return
        _begin(job, now)
    batch = await _batch(session, job, "Contact dedupe", now)
    await session.commit()
    refs = await dedupe.references(session)
    failed = list((job.cursor or {}).get("failed", []))
    # With the stop turned off, these stay unmerged and listed in the report. They're never merged without a person.
    groups = [group for group in plan.groups if str(dedupe.survivor_of(group).id) not in failed and not dedupe.crosses_domains(group)]
    merged = int((job.counts or {}).get("merged") or 0)
    done_groups = int((job.counts or {}).get("merged_groups") or 0)
    for position, group in enumerate(groups, 1):
        if time.monotonic() > deadline:
            break
        try:
            async with session.begin_nested():
                merged += await dedupe.merge_group(session, batch, group, refs, now)
                done_groups += 1
        except SQLAlchemyError as error:
            # One bad group waits in the report rather than holding up the rest.
            logger.warning("A merge group failed: %s", type(error).__name__)
            failed.append(str(dedupe.survivor_of(group).id))
            job.cursor = {**(job.cursor or {}), "failed": failed}
            _count(job, failed=len(failed))
        if position % _MERGES_PER_COMMIT == 0:
            _count(job, merged=merged, merged_groups=done_groups)
            await session.commit()
            await session.refresh(job, attribute_names=["status"])
            if job.status != RUNNING:
                return
    else:
        held = len(plan.across_domains)
        _count(job, merged=merged, merged_groups=done_groups, held_across_domains=held, contacts_after=plan.total - merged if not failed else None)
        batch.counts = {"merged": merged, "groups": done_groups, "failed": len(failed)}
        _finish(job, now)
    _count(job, merged=merged, merged_groups=done_groups)
    await session.commit()


async def _read_stage(session: AsyncSession, job: MigrationJobRecord, reading: history.Reading, source: history.HistorySource, stage: str, deadline: float) -> bool:
    if stage in (history.LEADS, history.EMAILS):
        return await history.walk(reading, source, stage, deadline=deadline)
    if stage == history.LINK:
        await history.link_gmail(reading)
        return True
    derived = await history_fields.derive(session, reading.batch, reading.now)
    job.report = {**(job.report or {}), "by_rep": derived.pop("by_rep")}
    _count(job, **derived)
    reading.batch.counts = dict(job.counts or {})
    await session.commit()
    return True


async def _history_steps(session: AsyncSession, job: MigrationJobRecord, source: history.HistorySource, now: datetime, deadline: float) -> None:
    if job.status == NOT_STARTED:
        cursor = dict(job.cursor or {})
        report = dict(cursor.get("report") or {})
        reading = await history.start(session, job, now)
        if not await history.walk(reading, source, history.COUNT, deadline=deadline, report=report):
            return
        job.report, job.status, job.cursor, job.updated_at = report, DRY_RUN_DONE, {"stage": history.LEADS}, now
        await session.commit()
    if job.status == DRY_RUN_DONE:
        _begin(job, now)
        await session.commit()
    if job.status != RUNNING:
        return
    batch = await _batch(session, job, "Campaign history", now)
    await session.commit()
    reading = await history.start(session, job, now, batch)
    stage = (job.cursor or {}).get("stage") or history.LEADS
    while stage in _FIELD_STAGES and time.monotonic() < deadline:
        if not await _read_stage(session, job, reading, source, stage, deadline):
            return
        position = _FIELD_STAGES.index(stage) + 1
        stage = _FIELD_STAGES[position] if position < len(_FIELD_STAGES) else "finished"
        kept = {name: value for name, value in (job.cursor or {}).items() if name in ("batch", "campaigns")}
        job.cursor = {**kept, "stage": stage}
        await session.commit()
    if stage == "finished":
        _finish(job, now)
        await session.commit()


async def run_history(session: AsyncSession, source: history.HistorySource | None, now: datetime, deadline: float) -> None:
    job = await _job(session, M4)
    earlier = await _job(session, M3)
    if earlier.status != DONE or job.status not in (NOT_STARTED, DRY_RUN_DONE, RUNNING):
        return
    if source is None:
        _stop(job, "Instantly isn't connected here, so there's no history to read.", now)
        await session.commit()
        return
    try:
        await _history_steps(session, job, source, now, deadline)
        if (job.cursor or {}).get("errors"):
            job.cursor = {**job.cursor, "errors": 0}
            await session.commit()
    except history.SourceBusy:
        await session.rollback()
    except Exception as error:  # noqa: BLE001
        # Instantly being down for a while shouldn't end the job, but it shouldn't go on trying forever either.
        await session.rollback()
        logger.warning("Reading the campaign history failed: %s", type(error).__name__)
        job = await _job(session, M4)
        errors = int((job.cursor or {}).get("errors") or 0) + 1
        job.cursor = {**(job.cursor or {}), "errors": errors}
        if errors >= MAX_READ_ERRORS:
            _stop(job, f"Reading the history failed {errors} times in a row: {str(error)[:300]}", now)
        await session.commit()


async def run_eligibility(session: AsyncSession, now: datetime) -> None:
    job = await _job(session, M5)
    earlier = await _job(session, M4)
    if earlier.status != DONE or job.status not in (NOT_STARTED, RUNNING):
        return
    plan = await eligibility.build(session, now)
    report = plan.report()
    job.report, job.status, job.updated_at = report, DRY_RUN_DONE, now
    _begin(job, now)
    batch = await journal.open_batch(session, M5, "Prospecting eligibility", None, now)
    await eligibility.save(session, batch, plan, now, eligibility.held_users(await session.get(_s, 1)))
    _count(job, **{name: report[name] for name in ("eligible", "older_review", *eligibility.MODES, "left_out")})
    batch.counts = dict(job.counts)
    _finish(job, now)
    await session.commit()


async def tick(sessions: Any, source: history.HistorySource | None, now: datetime, *, budget: int = BUDGET_SECONDS, google: Workspace | None = None) -> dict[str, Any]:
    """One go at everything that's due."""
    deadline = time.monotonic() + budget
    async with sessions() as session:
        if not await _lease(session, now):
            return {"skipped": "Not confirmed yet, or a tick is already running."}
        renewing = asyncio.create_task(_keep_lease(sessions, now))
        try:
            state = await session.get(_s, 1, populate_existing=True)
            await run_sheets_job(session, now)
            await existing_import.run(session, google, state, now, deadline)
            # Mid-import, they'd be counting half of it. They run again once it's in (spec 31.16).
            if not existing_import.is_importing(await _job(session, M2B)):
                await run_dedupe(session, state, now, deadline)
                await run_history(session, source, now, deadline)
                await run_eligibility(session, now)
            # The history step can roll back after a failed read, which expires what was loaded.
            state = await session.get(_s, 1, populate_existing=True)
            await studio_jobs.reconcile(session, state, now)
            await studio_jobs.run_intent(session, state, now)
            await studio_jobs.run_prospecting(session, state, now)
            await older_review.run_approved(session, state, now)
            await studio_jobs.run_domains(session, state, now)
            await linkedin.run_mapping(session, state, linkedin.source_of(state), now, deadline)
            await monday_drafts.run_drafts(session, state, now)
        finally:
            renewing.cancel()
            await asyncio.gather(renewing, return_exceptions=True)
            await session.rollback()
            await session.execute(update(_s).where(_s.id == 1).values(tick_until=None))
            await session.commit()
        jobs = (await session.scalars(select(_j))).all()
        return {job.key: job.status for job in jobs}
