"""A research run from button or schedule to queue: queue it, start it in Studio, poll until it ends, take in the results.

The tick does the Studio work, every minute, so a request never waits on Studio and a worker that dies loses nothing:
rows are claimed with SKIP LOCKED, and a crash before the commit leaves the run where it was.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import Studio, StudioError, StudioNotConnected, StudioTimeout, studio_client
from gtm.modules.dealcycle import intake as deal_cycle_intake, payload as deal_cycle_payload
from gtm.modules.dealcycle.vocabulary import SLOTS as DEAL_CYCLE_SLOTS
from gtm.modules.deals import stage_notes
from gtm.modules.events import slots as event_slots
from gtm.modules.events import sweeps as event_sweeps
from gtm.modules.intent import payload as intent_payload
from gtm.modules.intent import results as intent_results
from gtm.modules.intent import schedule as intent_schedule
from gtm.modules.intent import sweep as intent_sweep
from gtm.modules.intent import watchlist as intent_watchlist
from gtm.modules.intent.vocabulary import SLOTS as INTENT_SLOTS
from gtm.modules.notifications import events as notification_events
from gtm.modules.outreach import drafter as outreach_drafter, pieces as outreach_pieces, replies as outreach_replies, tick as outreach_tick
from gtm.modules.outreach.vocabulary import DRAFTER_SLOTS, REPLY_SLOTS
from gtm.modules.migration import unknown_domains
from gtm.modules.prospect_runs import batches as prospect_batches, domain_fit, domain_fit_web
from gtm.modules.prospect_runs import payload as prospect_payload
from gtm.modules.prospect_runs import planning as prospect_planning
from gtm.modules.prospect_runs import results as prospect_results
from gtm.modules.prospect_runs.vocabulary import SLOT as PROSPECT_SLOT, SLOTS as PROSPECT_SLOTS
from gtm.modules.sequences import template_writer
from gtm.modules.intake import automation as lead_automation, location as lead_location, qualify_leads
from gtm.modules.advocacy import reference_slot
from gtm.modules.marketing_ads import service as ads_review
from gtm.modules.sourcing import backlog, connection, exa_cap, ingest, known, pacing, past_context, qualify, returning, review, rework, slot_health, source_state, tick_steps, runs_marketing as marketing_runs, settings as sourcing_settings
from gtm.modules.sourcing.run_counts import counts_of as _counts
from gtm.modules.sourcing.run_failures import after_failure as _after_failure
from gtm.modules.sourcing.models import REQUIRED_SLOT_KIND, WRONG_KIND_MESSAGE, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES, MOTIONS, SCHEDULE_WINDOW_MINUTES, SECTION_OF, START_RETRY_SECONDS, TEST_RUN_DEFAULTS
from gtm.modules.watchtower import queue as watch_queue
from gtm.platform import workspace
from gtm.platform.clock import zone_for
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict
from gtm.platform.secrets import unseal
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
# How many returning companies' context goes in the run payload. The cards always get theirs at insert.
PAST_CONTEXT_IN_PAYLOAD = 200
_BATCH = 20
_STALE_QUEUED = timedelta(days=1)


async def studio_connected(session: AsyncSession) -> bool:
    """Whether research could start: its webhook is in Settings."""
    return (await sourcing_settings.slot_for_motion(session, "M1")).ready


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
    if not slot.ready:
        raise Conflict(f"The {slot.key} slot has no webhook yet. Add it in Settings → Agents & Workflows.")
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
        **({} if get_settings().studio_known_lists_by_lookup else {"known_domains": skip.domains, "known_company_names": skip.company_names}),
        **await source_state.payload_key(session, run, today),
        "limits": {"exa_searches_per_run": exa_cap.cap_for(run, motion_settings)},
        "mock_run": run.is_test,
        # The spec doesn't define category_map yet; Studio gets the key so its template resolves.
        "data": json.dumps({"past_context": _past_context_payload(skip, contexts), "category_map": []}, default=str),
    }


def _fail(run: StudioRunRecord, error: str, now: datetime) -> None:
    run.status, run.error, run.ended_at = "failed", error, now


async def _payload_for(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    if run.job_slot in INTENT_SLOTS.values():
        return await intent_payload.build(session, run, now)
    if run.job_slot == event_sweeps.SLOT:
        return await event_sweeps.build_payload(session, run, now.date())
    if run.job_slot in event_slots.BUILD:
        return await event_slots.BUILD[run.job_slot](session, run, now)
    if run.job_slot in PROSPECT_SLOTS:
        return await (prospect_batches.build(session, run, now) if prospect_batches.is_batch(run) else prospect_payload.build(session, run, now))
    if unknown_domains.is_lookup(run):
        return unknown_domains.build(run)
    if run.job_slot in (qualify.SLOT, qualify_leads.SLOT):
        return await (qualify_leads if run.job_slot == qualify_leads.SLOT else qualify).build(session, run)
    if run.job_slot in (builders := {lead_location.SLOT: lead_location, **dict.fromkeys(domain_fit.SLOTS, domain_fit), ads_review.SLOT: ads_review, template_writer.SLOT: template_writer, **marketing_runs.builders_for(run.job_slot), reference_slot.SLOT: reference_slot}):
        return await builders[run.job_slot].build(session, run, now)
    if run.job_slot in DRAFTER_SLOTS.values():
        return await outreach_drafter.build(session, run, now)
    if run.job_slot in outreach_pieces.SLOTS.values():
        return await outreach_pieces.build(session, run, now)
    if run.job_slot in REPLY_SLOTS.values():
        return await outreach_replies.build(session, run, now)
    if run.job_slot in DEAL_CYCLE_SLOTS:
        return await deal_cycle_payload.build(session, run, now)
    if run.job_slot in rework.SLOTS:
        return await rework.build(session, run)
    return await build_payload(session, run, now.date())


def _flatten(run: StudioRunRecord, payload: dict[str, Any]) -> dict[str, Any]:
    """Everything goes inside ``data`` now, with the ID Studio has to send back (spec 29.1)."""
    nested = json.loads(payload["data"]) if isinstance(payload.get("data"), str) else {}
    return {**{key: value for key, value in payload.items() if key != "data"}, **nested, "crm_run_id": str(run.id)}


def _entity_of(run: StudioRunRecord) -> tuple[str | None, uuid.UUID | None]:
    request = run.request or {}
    drafts = request.get("draft_ids") or []
    found = ("deal", request.get("deal_id")) if request.get("deal_id") else ("company", request.get("company_id")) if request.get("company_id") else ("sourcing_account", request.get("sourcing_account_id")) if request.get("sourcing_account_id") else ("outreach_draft", drafts[0]) if len(drafts) == 1 else (None, None)
    return (found[0], uuid.UUID(str(found[1]))) if found[1] else (None, None)


async def _could_not_start(session: AsyncSession, run: StudioRunRecord, error: str, now: datetime) -> None:
    _fail(run, error, now)
    await _after_failure(session, run, now)
    await notification_events.run_stopped(session, run, "didn't start", now)
    run.status = "failed_to_start"


@workspace.in_runs_workspace
async def _start(session: AsyncSession, run: StudioRunRecord, studio: Studio, now: datetime) -> None:
    if await marketing_runs.refuse_start(session, run, now):  # new-flow agent spend cap: a named agent's run is refused here, before anything reaches Studio
        return
    slot = await sourcing_settings.get_slot(session, run.job_slot)
    # Studio gives no run ID, so this is what the run's known by.
    run.execution_id = str(run.id)
    try:
        payload = await _payload_for(session, run, now)
    except StudioError as exc:
        _fail(run, str(exc), now)
        await _after_failure(session, run, now)
        return
    data = _flatten(run, payload)
    text = json.dumps(data, default=str)
    run.payload_hash = hashlib.sha256(text.encode()).hexdigest()
    run.entity_type, run.entity_id = _entity_of(run)
    try:
        if slot.kind == "agent":
            if not slot.studio_id or slot.key in REQUIRED_SLOT_KIND:  # a slot that must be a workflow never calls Studio as an agent
                raise StudioNotConnected(WRONG_KIND_MESSAGE if slot.key in REQUIRED_SLOT_KIND else f"The {run.job_slot} job has no agent ID. An admin can add it in Settings → Agents & Workflows.")
            metadata = {"crm_run_id": str(run.id), "job": run.job_slot, "entity_type": run.entity_type or "", "entity_id": str(run.entity_id or "")}
            await studio.run_agent(await connection.agent_access(session), agent_id=slot.studio_id, query=unknown_domains.message(run) if unknown_domains.is_lookup(run) else text, metadata=metadata)
        else:
            url = unseal(slot.webhook_sealed)
            if not url:
                raise StudioNotConnected(f"The {run.job_slot} slot has no webhook. An admin can add it in Settings → Agents & Workflows.")
            await studio.trigger_workflow(url, {"data": text})
    except StudioNotConnected as exc:
        await _could_not_start(session, run, str(exc), now)
        return
    except StudioError as exc:
        if not (isinstance(exc, StudioTimeout) and marketing_runs.is_named(run.job_slot)):  # a slow answer from a NAMED agent's webhook means the paid run may be under way: it is never sent twice (the crm_run_id is its one id), it waits for its callback and the sweeper (otherwise it stays queued for the next try; a call that did reach Studio still lands its result on this run, once)
            if run.start_attempts >= len(START_RETRY_SECONDS):
                await _could_not_start(session, run, str(exc), now)
                return
            run.next_attempt_at, run.start_attempts, run.error = now + timedelta(seconds=START_RETRY_SECONDS[run.start_attempts]), run.start_attempts + 1, str(exc)
            return
    run.status, run.started_at, run.error, run.next_attempt_at = "running", now, None, None
    if "known_domains" in payload:
        run.counts = {**(run.counts or {}), "known_domains_sent": len(payload["known_domains"])}
    if isinstance(payload.get("limits"), dict) and "exa_searches_per_run" in payload["limits"]:
        run.counts = {**(run.counts or {}), "exa_searches_cap": payload["limits"]["exa_searches_per_run"]}
    if "source_state" in payload:
        run.counts = {**(run.counts or {}), "source_state_sent": len(payload["source_state"]), "source_state_bytes": len(json.dumps(payload["source_state"], default=str))}


@workspace.in_runs_workspace
async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """End a run and take in its results, once. A domain look-up uses the re-research slot, but the migration's own tick takes in what it found."""
    if run.job_slot in PROSPECT_SLOTS:
        ending = prospect_batches.finish if prospect_batches.is_batch(run) else prospect_results.finish
    else:
        ending = {**dict.fromkeys(INTENT_SLOTS.values(), intent_results.finish), event_sweeps.SLOT: event_sweeps.finish, **event_slots.FINISH, qualify.SLOT: qualify.finish, qualify_leads.SLOT: qualify_leads.end, lead_location.SLOT: lead_location.finish, ads_review.SLOT: ads_review.finish, **marketing_runs.finishers_for(run.job_slot), reference_slot.SLOT: reference_slot.finish, **dict.fromkeys(domain_fit.SLOTS, domain_fit.finish), template_writer.SLOT: template_writer.finish, **dict.fromkeys(DRAFTER_SLOTS.values(), outreach_drafter.finish), **dict.fromkeys(outreach_pieces.SLOTS.values(), outreach_pieces.finish), **dict.fromkeys(REPLY_SLOTS.values(), outreach_replies.finish), **dict.fromkeys(rework.SLOTS, rework.finish), **dict.fromkeys(DEAL_CYCLE_SLOTS, deal_cycle_intake.finish)}.get(run.job_slot)
    if ending is not None and not unknown_domains.is_lookup(run):
        await ending(session, run, status=status, output=output, error=error, now=now, partial=partial)
        return
    tally: ingest.Tally | None = None
    first_take = run.ingested_at is None
    # The gate drops a company that's already in the CRM, which is every one the migration looks up. It places those itself.
    if output and run.ingested_at is None and not (run.request or {}).get("migration_job"):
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
    exa_cap.note_overspend(run)
    if status == "succeeded" and first_take and not unknown_domains.is_lookup(run):
        await source_state.apply_results(session, run, output, now)
    # The migration's runs add up on Settings → Migration. Dozens of finished emails wouldn't help anyone.
    if not (run.request or {}).get("migration_job"):
        await notification_events.run_finished(session, run, failed=status == "failed", now=now)


def max_minutes(slot: StudioJobSlotRecord, run: StudioRunRecord) -> int:
    """How long this run has. Prospecting's limit is per 10 accounts (spec 29.2)."""
    limit = slot.max_run_minutes or sourcing_settings.default_max_minutes(slot.key)
    accounts = (run.request or {}).get("company_ids")
    return limit * max(1, math.ceil(len(accounts) / 10)) if slot.key == PROSPECT_SLOT and isinstance(accounts, list) else limit


async def _check_time(session: AsyncSession, run: StudioRunRecord, now: datetime) -> None:
    """Studio tells the CRM when a run ends, so all that's left to watch for is one that never does."""
    slot = await session.get(StudioJobSlotRecord, run.job_slot)
    minutes = max_minutes(slot, run) if slot is not None else sourcing_settings.default_max_minutes(run.job_slot)
    if run.started_at is None or now - run.started_at <= timedelta(minutes=minutes):
        return
    await finish(session, run, status="failed", output=None, error=f"No result within {minutes} minute{'s' if minutes != 1 else ''}.", now=now)
    await _after_failure(session, run, now)
    await notification_events.run_stopped(session, run, "sent no result", now)
    run.status = "no_result"


async def _claim(session: AsyncSession, run_id: uuid.UUID, status: str) -> StudioRunRecord | None:
    return await session.scalar(select(StudioRunRecord).where(StudioRunRecord.id == run_id, StudioRunRecord.status == status).with_for_update(skip_locked=True).execution_options(populate_existing=True))


async def _each(session: AsyncSession, status: str, work: Any, *, due_by: datetime) -> int:
    # A backfill's runs are queued for later, so one big one doesn't start all at once.
    ids = (await session.scalars(select(StudioRunRecord.id).where(StudioRunRecord.status == status, or_(StudioRunRecord.next_attempt_at.is_(None), StudioRunRecord.next_attempt_at <= due_by), or_(StudioRunRecord.job_slot.not_in(PROSPECT_SLOTS), StudioRunRecord.queued_at <= due_by)).order_by(StudioRunRecord.queued_at).limit(_BATCH))).all()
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
    """A queued run the tick keeps failing on stops being retried after a day, and says so."""
    stale = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.status == "queued", StudioRunRecord.queued_at < now - _STALE_QUEUED).with_for_update(skip_locked=True))).all()
    for run in stale:
        run.status, run.ended_at, run.error = "failed", now, "The CRM couldn't start this run, so it stopped trying. The worker logs have the error."
        await notification_events.run_finished(session, run, failed=True, now=now)
        await _after_failure(session, run, now)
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
        if not slot.ready:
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


async def tick(session: AsyncSession, studio: Studio | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Fire what's due, start what's queued, and notice anything that's gone quiet. Results themselves arrive at the results endpoint.

    Each step runs on its own (sourcing/tick_steps.py): one that fails is rolled back and named in ``failed_steps``, and the rest still run, so a bad
    step can't stop queued runs from starting or silent ones from timing out."""
    current = now or utc_now_naive()
    client = studio or studio_client()
    steps = tick_steps.Steps(session)
    run = steps.run
    allowed = schedule_allowed()
    await run("intent watch list", lambda: intent_watchlist.reconcile(session, current), None)
    fired = await run("scheduled runs", lambda: _fire_schedules(session, current), 0)
    await run("watch queue", lambda: watch_queue.nightly_if_due(session, current), None)
    planned = await run("intent plan", lambda: intent_schedule.plan_if_due(session, current, allowed=allowed, sweep=intent_sweep.run), 0)
    await run("event sweeps", lambda: event_sweeps.plan_due(session, current, allowed=allowed), None)
    await run("prospect batches", lambda: prospect_planning.plan_backlogged(session, current, allowed=allowed), None)
    outreach = await run("outreach", lambda: outreach_tick.run(session, current, allowed=allowed), {})
    reworks = await run("reworks", lambda: rework.plan(session, current), 0)
    # Returning accounts are re-qualified before anything's spent on them, at most a day's cap (sourcing/returning.py).
    if allowed:
        await run("returning scan", lambda: returning.scan(session, current), None)
        await run("returning send", lambda: returning.send_due(session, current), None)
    await run("qualify", lambda: qualify.plan(session, current, allowed=allowed), None)
    await run("lead automation", lambda: lead_automation.tick(session, current, allowed=allowed), 0)
    await run("email domain check", lambda: domain_fit_web.plan_both(session, current, allowed=allowed), 0)
    await run("pacing", lambda: pacing.hold_over_limit(session, current), 0)
    started = await run("start queued runs", lambda: _each(session, "queued", lambda row: _start(session, row, client, current), due_by=current), 0)
    checked = await run("time running runs", lambda: _each(session, "running", lambda row: _check_time(session, row, current), due_by=current), 0)
    await run("stale queued runs", lambda: _give_up_on_stale(session, current), None)
    await run("intent release", lambda: intent_schedule.release_finished(session, utc_now_naive()), None)
    await run("voice transcripts", lambda: review.fail_stale_transcripts(session, current), None)
    await run("stage-note transcripts", lambda: stage_notes.fail_stale_transcripts(session, current), None)
    woken = await run("snoozed accounts", lambda: backlog.wake_snoozed(session, current.date()), 0)
    slots_told = await run("slot health", lambda: slot_health.check(session, current), 0)
    return {"fired": fired, "intent_runs_planned": planned, "reworks_planned": reworks, "started": started, "checked": checked, "woken": woken, "slots_told": slots_told, **steps.summary(), **outreach}
