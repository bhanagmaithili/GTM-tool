"""A research run from button or schedule to queue: queue it, start it in Studio, poll until it ends, take in the results.

The tick does the Studio work, every minute, so a request never waits on Studio and a worker that dies loses nothing:
rows are claimed with SKIP LOCKED, and a crash before the commit leaves the run where it was.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import Studio, StudioClient, StudioError
from gtm.modules.deals import stage_notes
from gtm.modules.events import sweeps as event_sweeps
from gtm.modules.intent import payload as intent_payload
from gtm.modules.intent import results as intent_results
from gtm.modules.intent import schedule as intent_schedule
from gtm.modules.intent import sweep as intent_sweep
from gtm.modules.intent import watchlist as intent_watchlist
from gtm.modules.intent.vocabulary import SLOT as INTENT_SLOT
from gtm.modules.notifications import events as notification_events
from gtm.modules.outreach import drafter as outreach_drafter
from gtm.modules.outreach import tick as outreach_tick
from gtm.modules.outreach.vocabulary import DRAFTER_SLOT
from gtm.modules.prospect_runs import payload as prospect_payload
from gtm.modules.prospect_runs import planning as prospect_planning
from gtm.modules.prospect_runs import results as prospect_results
from gtm.modules.prospect_runs.vocabulary import SLOT as PROSPECT_SLOT
from gtm.modules.sourcing import backlog, ingest, known, loop, past_context, review
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES, MOTIONS, RUN_TIMEOUT_MINUTES, SCHEDULE_WINDOW_MINUTES, SECTION_OF, TEST_RUN_DEFAULTS
from gtm.modules.watchtower import queue as watch_queue
from gtm.platform.clock import zone_for
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)

# How many returning companies' context goes in the run payload. The cards always get theirs at insert.
PAST_CONTEXT_IN_PAYLOAD = 200
_BATCH = 20
_GIVE_UP_GRACE_MINUTES = 30


def studio_client() -> StudioClient:
    settings = get_settings()
    return StudioClient(settings.studio_base_url, settings.studio_api_token)


def studio_connected() -> bool:
    return bool(get_settings().studio_api_token)


def schedule_allowed() -> bool:
    settings = get_settings()
    return settings.is_production or settings.sourcing_enable_nonprod_schedule


async def active_run(session: AsyncSession, motion: str, *, is_test: bool) -> StudioRunRecord | None:
    stmt = select(StudioRunRecord).where(StudioRunRecord.motion == motion, StudioRunRecord.is_test.is_(is_test), StudioRunRecord.status.in_(ACTIVE_RUN_STATES)).limit(1)
    return await session.scalar(stmt)


async def queue_run(
    session: AsyncSession, motion: str, *, mock_run: bool = False, started_by: uuid.UUID | None = None,
    target_qualified: int | None = None, max_researched: int | None = None, max_rounds: int | None = None,
) -> StudioRunRecord:  # fmt: skip
    """Put a run in line for the tick. One real run per motion at a time, and one test."""
    if await active_run(session, motion, is_test=mock_run) is not None:
        raise Conflict(f"A {'test ' if mock_run else ''}run for {motion} is already going.")
    slot = await sourcing_settings.slot_for_motion(session, motion)
    if not slot.enabled:
        raise Conflict(f"The {slot.key} slot is switched off in Settings → Agents & Workflows.")
    if not slot.studio_id:
        raise Conflict(f"The {slot.key} slot has no Studio ID yet. Add it in Settings → Agents & Workflows.")
    motion_settings = sourcing_settings.motion_of(await sourcing_settings.load(session), motion)
    defaults = TEST_RUN_DEFAULTS if mock_run else motion_settings
    run = StudioRunRecord(
        job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section=SECTION_OF[motion], motion=motion, is_test=mock_run,
        target_qualified=(target_qualified if mock_run and target_qualified else defaults["target_qualified"]),
        max_researched=(max_researched if mock_run and max_researched else defaults["max_researched"]),
        max_rounds=(max_rounds if mock_run and max_rounds else defaults["max_rounds"]),
        started_by_id=started_by, queued_at=utc_now_naive(), counts={}, skipped=[],
    )  # fmt: skip
    session.add(run)
    try:
        await session.commit()
    except IntegrityError:
        # Someone else's press got there between the check and this insert.
        await session.rollback()
        raise Conflict(f"A {'test ' if mock_run else ''}run for {motion} is already going.") from None
    return run


def _past_context_payload(skip: known.SkipList, contexts: dict[uuid.UUID, dict[str, Any]]) -> dict[str, Any]:
    by_domain: dict[str, Any] = {}
    for domain, found in skip.returning_domains.items():
        if len(by_domain) >= PAST_CONTEXT_IN_PAYLOAD:
            break
        if found.company_id in contexts:
            by_domain[domain] = contexts[found.company_id]
    return by_domain


async def build_payload(session: AsyncSession, run: StudioRunRecord, today: date) -> dict[str, Any]:
    """The spec's 8.1 payload. Studio templates read top-level values, so nested objects go as a JSON string in ``data``."""
    skip = await known.build(session, today)
    motion_settings = sourcing_settings.motion_of(await sourcing_settings.load(session), run.motion or "")
    returning_ids = list(skip.returning_company_ids)[:PAST_CONTEXT_IN_PAYLOAD]
    contexts = await past_context.build(session, set(returning_ids))
    return {
        "motion": run.motion,
        "target_qualified": run.target_qualified,
        "max_researched": run.max_researched,
        "max_rounds": run.max_rounds,
        "sources": ",".join(motion_settings.get("sources") or []),
        "known_domains": skip.domains,
        "known_company_names": skip.company_names,
        "mock_run": run.is_test,
        # The spec doesn't define category_map yet; Studio gets the key so its template resolves.
        "data": json.dumps({"past_context": _past_context_payload(skip, contexts), "category_map": []}, default=str),
    }


def _fail(run: StudioRunRecord, error: str, now: datetime) -> None:
    run.status, run.error, run.ended_at = "failed", error, now


async def _after_failure(session: AsyncSession, run: StudioRunRecord) -> None:
    """A run that ended without reaching ``finish``. What it was working on shouldn't look as if it's still going."""
    if run.job_slot == PROSPECT_SLOT:
        await prospect_results.note_failure(session, run)
    elif run.job_slot == DRAFTER_SLOT:
        await outreach_drafter.note_failure(session, run)


async def _start(session: AsyncSession, run: StudioRunRecord, studio: Studio, now: datetime) -> None:
    slot_row = await sourcing_settings.get_slot(session, run.job_slot)
    workflow_id = slot_row.studio_id
    run.workflow_id = workflow_id
    if not workflow_id:
        _fail(run, f"The {run.job_slot} slot has no Studio ID.", now)
        await _after_failure(session, run)
        return
    try:
        if run.job_slot == INTENT_SLOT:
            payload = await intent_payload.build(session, run, now)
        elif run.job_slot == event_sweeps.SLOT:
            payload = await event_sweeps.build_payload(session, run, now.date())
        elif run.job_slot == PROSPECT_SLOT:
            payload = await prospect_payload.build(session, run, now)
        elif run.job_slot == DRAFTER_SLOT:
            payload = await outreach_drafter.build(session, run, now)
        else:
            payload = await build_payload(session, run, now.date())
        run.execution_id = await studio.start(workflow_id, payload)
    except StudioError as exc:
        _fail(run, str(exc), now)
        await _after_failure(session, run)
        return
    run.status, run.started_at, run.error = "running", now, None
    if "known_domains" in payload:
        run.counts = {**(run.counts or {}), "known_domains_sent": len(payload["known_domains"])}


def _counts(run: StudioRunRecord, output: dict[str, Any] | None, tally: ingest.Tally | None, now: datetime, *, partial: bool) -> dict[str, Any]:
    output = output or {}
    accounts = output.get("accounts") if isinstance(output.get("accounts"), list) else []
    cross = output.get("cross_routed") if isinstance(output.get("cross_routed"), list) else []
    return {
        **(run.counts or {}),
        "rounds": output.get("rounds"),
        "researched_count": output.get("researched_count"),
        "qualified_count": output.get("qualified_count", len(accounts)),
        "cross_routed_count": len(cross),
        "skipped_known_count": output.get("skipped_known_count"),
        "crm_duplicates_dropped": tally.duplicates_dropped if tally else 0,
        "possible_duplicates": tally.possible_duplicates if tally else 0,
        "routed_to_existing": tally.routed_to_existing if tally else 0,
        "inserted": tally.inserted if tally else 0,
        "others_stored": tally.others_stored if tally else 0,
        "exa_fallbacks": output.get("exa_fallbacks"),
        "sources_used": output.get("sources_used") if isinstance(output.get("sources_used"), list) else [],
        "duration_sec": int((now - run.started_at).total_seconds()) if run.started_at else None,
        "partial": partial,
    }


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """End a run and take in its results, once."""
    if run.job_slot == INTENT_SLOT:
        await intent_results.finish(session, run, status=status, output=output, error=error, now=now, partial=partial)
        return
    if run.job_slot == event_sweeps.SLOT:
        await event_sweeps.finish(session, run, status=status, output=output, error=error, now=now, partial=partial)
        return
    if run.job_slot == PROSPECT_SLOT:
        await prospect_results.finish(session, run, status=status, output=output, error=error, now=now, partial=partial)
        return
    if run.job_slot == DRAFTER_SLOT:
        await outreach_drafter.finish(session, run, status=status, output=output, error=error, now=now, partial=partial)
        return
    tally: ingest.Tally | None = None
    if output and run.ingested_at is None:
        tally = await ingest.apply(session, run, output, now.date())
        run.ingested_at = now
        run.skipped = tally.skipped
    if run.ingested_at is None or tally is not None:
        run.counts = _counts(run, output, tally, now, partial=partial)
    if output:
        run.health = output.get("health") if isinstance(output.get("health"), dict) else run.health
        usage = output.get("tokens_or_credits") or output.get("usage") or output.get("credits")
        run.tokens_or_credits = usage if isinstance(usage, dict) else run.tokens_or_credits
    run.status, run.ended_at, run.error = status, now, error
    await notification_events.run_finished(session, run, failed=status == "failed", now=now)


async def _poll(session: AsyncSession, run: StudioRunRecord, studio: Studio, now: datetime) -> None:
    timed_out = run.started_at is not None and now - run.started_at > timedelta(minutes=RUN_TIMEOUT_MINUTES)
    try:
        execution = await studio.execution(run.execution_id or "")
    except StudioError as exc:
        if timed_out:
            await finish(session, run, status="failed", output=None, error=f"Timed out after {RUN_TIMEOUT_MINUTES} minutes; last check: {exc}", now=now)
        else:
            # A blip: the next tick asks again, and the timeout bounds it.
            run.error = str(exc)
            logger.warning("sourcing: couldn't read execution %s: %s", run.execution_id, exc)
        return
    status = execution.get("status")
    if status == "succeeded":
        output = ingest.read_final(execution)
        if output is None:
            await finish(session, run, status="failed", output=ingest.read_partial(execution), error="Studio finished, but its output couldn't be read.", now=now, partial=True)
        else:
            await finish(session, run, status="succeeded", output=output, error=None, now=now)
    elif status == "failed":
        await finish(session, run, status="failed", output=ingest.read_partial(execution), error=str(execution.get("error") or "Studio marked the run failed."), now=now, partial=True)
    elif timed_out:
        await finish(session, run, status="failed", output=ingest.read_partial(execution), error=f"Timed out after {RUN_TIMEOUT_MINUTES} minutes.", now=now, partial=True)
    else:
        run.error = None


async def _claim(session: AsyncSession, run_id: uuid.UUID, status: str) -> StudioRunRecord | None:
    return await session.scalar(select(StudioRunRecord).where(StudioRunRecord.id == run_id, StudioRunRecord.status == status).with_for_update(skip_locked=True).execution_options(populate_existing=True))


async def _each(session: AsyncSession, status: str, work: Any, *, due_by: datetime) -> int:
    # A backfill's runs are queued for later, so one big one doesn't start all at once.
    ids = (await session.scalars(select(StudioRunRecord.id).where(StudioRunRecord.status == status, or_(StudioRunRecord.job_slot != PROSPECT_SLOT, StudioRunRecord.queued_at <= due_by)).order_by(StudioRunRecord.queued_at).limit(_BATCH))).all()
    await session.commit()
    done = 0
    for run_id in ids:
        run = await _claim(session, run_id, status)
        if run is None:
            await session.commit()
            continue
        try:
            await work(run)
            await session.commit()
            done += 1
        except Exception:
            # One bad run doesn't stop the others, and its work rolls back whole.
            await session.rollback()
            logger.exception("sourcing: run %s failed in the tick", run_id)
    return done


async def _give_up_on_stale(session: AsyncSession, now: datetime) -> None:
    """A run the tick keeps failing on stops being retried once it's past the timeout, and says so."""
    cutoff = now - timedelta(minutes=RUN_TIMEOUT_MINUTES + _GIVE_UP_GRACE_MINUTES)
    stale = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.status.in_(ACTIVE_RUN_STATES), func.coalesce(StudioRunRecord.started_at, StudioRunRecord.queued_at) < cutoff))).all()
    for run in stale:
        run.status, run.ended_at, run.error = "failed", now, "The CRM couldn't process this run, so it stopped trying. The worker logs have the error."
        await notification_events.run_finished(session, run, failed=True, now=now)
        await _after_failure(session, run)
    await session.commit()


def scheduled_moment(motion_settings: dict[str, Any], now: datetime) -> datetime | None:
    """When today's scheduled run was due (naive UTC), if that's within the last few minutes and today's a working day."""
    zone = zone_for(motion_settings.get("timezone"))
    local = now.replace(tzinfo=timezone.utc).astimezone(zone)
    if local.weekday() >= 5:
        return None
    hour, minute = (int(part) for part in str(motion_settings.get("run_time") or "09:00").split(":"))
    due = datetime.combine(local.date(), time(hour, minute), tzinfo=zone).astimezone(timezone.utc).replace(tzinfo=None)
    return due if due <= now < due + timedelta(minutes=SCHEDULE_WINDOW_MINUTES) else None


async def _fire_schedules(session: AsyncSession, now: datetime) -> int:
    if not schedule_allowed():
        return 0
    row = await sourcing_settings.load(session)
    fired = 0
    for motion in MOTIONS:
        motion_settings = sourcing_settings.motion_of(row, motion)
        if not motion_settings["enabled"]:
            continue
        due = scheduled_moment(motion_settings, now)
        if due is None:
            continue
        slot = await sourcing_settings.slot_for_motion(session, motion)
        if not slot.enabled:
            continue
        result = await session.execute(
            insert(StudioRunRecord).values(
                id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section=SECTION_OF[motion], motion=motion, is_test=False,
                target_qualified=motion_settings["target_qualified"], max_researched=motion_settings["max_researched"], max_rounds=motion_settings["max_rounds"],
                scheduled_for=due, queued_at=now, counts={}, skipped=[],
            ).on_conflict_do_nothing()  # Already fired this morning, or a run for this motion is still going.
        )  # fmt: skip
        fired += result.rowcount or 0
    await session.commit()
    return fired


async def tick(session: AsyncSession, studio: Studio | None = None, now: datetime | None = None) -> dict[str, int]:
    """Fire what's due, start what's queued, poll what's running."""
    current = now or utc_now_naive()
    client = studio or studio_client()
    await intent_watchlist.reconcile(session, current)
    fired = await _fire_schedules(session, current)
    await watch_queue.nightly_if_due(session, current)
    planned = await intent_schedule.plan_if_due(session, current, allowed=schedule_allowed(), sweep=intent_sweep.run)
    await event_sweeps.plan_due(session, current, allowed=schedule_allowed())
    await prospect_planning.plan_backlogged(session, current, allowed=schedule_allowed())
    outreach = await outreach_tick.run(session, current, allowed=schedule_allowed())
    started = await _each(session, "queued", lambda run: _start(session, run, client, current), due_by=current)
    polled = await _each(session, "running", lambda run: _poll(session, run, client, current), due_by=current)
    await _give_up_on_stale(session, current)
    await intent_schedule.release_finished(session)
    reviewing = await loop.tick(session, client, current)
    await review.fail_stale_transcripts(session, current)
    await stage_notes.fail_stale_transcripts(session, current)
    woken = await backlog.wake_snoozed(session, current.date())
    return {"fired": fired, "intent_runs_planned": planned, "started": started, "polled": polled, "woken": woken, **outreach, **reviewing}
