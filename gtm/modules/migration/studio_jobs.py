"""M6, M7 and M8 (spec 31.7 to 31.10, 31.16): what spends credits. Nothing here starts until Rakesh clicks its button, prospecting waits for existing data as well, and the guards can stop it."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent import schedule as intent_schedule
from gtm.modules.intent.models import IntentWatchRecord
from gtm.modules.intent.vocabulary import SLOT as INTENT_SLOT
from gtm.modules.migration import agency, eligibility, guards, journal, older_backlog, older_review, starts, unknown_domains
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationBatchRecord, MigrationJobRecord, MigrationSettingsRecord
from gtm.modules.migration.vocabulary import DONE, DRY_RUN_DONE, M1, M5, M6, M7, M8, INTENT_RUNS_AT_ONCE, MAX_RUNS_AT_ONCE, NOT_STARTED, PAUSED_BUDGET, PROSPECT_BATCH, PROSPECT_RUNS_AT_ONCE, RUNNING, STOPPED
from gtm.modules.notifications import service as notifications
from gtm.modules.notifications.events import crm_url
from gtm.modules.notifications.vocabulary import MIGRATION_STOPPED
from gtm.modules.prospect_runs import batches, queueing
from gtm.modules.sourcing import pacing
from gtm.modules.sourcing import ingest
from gtm.modules.sourcing.answers import answer_in
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES

logger = logging.getLogger(__name__)
BASELINE_CAP = 400
# Pacing halves the speed at 3 in a row, so this is what's left if that doesn't help.
FAILED_IN_A_ROW = 6
_ENDED_FAILED = ("failed", "failed_to_start", "no_result")
_j = MigrationJobRecord
_p = MigrationAccountPlanRecord
_r = StudioRunRecord
_w = IntentWatchRecord
_AGENCY = text(
    """
    SELECT c.id, c.name, c.domain FROM companies c
    JOIN users u ON u.id IN (c.assigned_to_id, c.sdr_id) AND u.role = 'agency'
    WHERE c.deleted_at IS NULL ORDER BY c.name
    """
)


def _count(job: MigrationJobRecord, **values: Any) -> None:
    job.counts = {**(job.counts or {}), **values}


def _bump(job: MigrationJobRecord, **values: int) -> None:
    _count(job, **{name: int((job.counts or {}).get(name) or 0) + value for name, value in values.items()})


def _can_go(started_at: datetime | None, job: MigrationJobRecord, now: datetime) -> bool:
    if job.status == DRY_RUN_DONE and started_at is not None:
        job.status, job.started_at, job.updated_at = RUNNING, job.started_at or now, now
    return job.status in (RUNNING, PAUSED_BUDGET) and not pacing.in_deal_watch_window(now)


async def _batch_of(session: AsyncSession, job: MigrationJobRecord, label: str, now: datetime) -> MigrationBatchRecord:
    cursor = dict(job.cursor or {})
    batch = await session.get(MigrationBatchRecord, cursor["batch"]) if cursor.get("batch") else None
    if batch is None or batch.status == "undone":
        batch = await journal.open_batch(session, job.key, label, None, now)
        job.cursor = {**cursor, "batch": str(batch.id)}
    return batch


async def _active(session: AsyncSession, key: str) -> int:
    return await session.scalar(select(func.count()).select_from(_r).where(_r.status.in_(ACTIVE_RUN_STATES), _r.request["migration_job"].astext == key)) or 0


async def _ready_slot(session: AsyncSession, key: str) -> StudioJobSlotRecord | None:
    slot = await session.get(StudioJobSlotRecord, key)
    return slot if slot is not None and slot.ready else None


async def _stop(session: AsyncSession, job: MigrationJobRecord, reason: str, now: datetime) -> None:
    """Nothing new goes, and Rakesh and DK are told. Rakesh restarts it from Settings → Migration (spec 31.10)."""
    job.status, job.stop_reason, job.updated_at = STOPPED, reason, now
    await notifications.emit(session, MIGRATION_STOPPED, {"dedupe": f"migration-stopped:{job.key}:{now.isoformat()}", "tokens": {"job": job.key, "reason": reason, "url": crm_url("/settings/migration")}}, now)


async def _settle_prospecting(session: AsyncSession, run: StudioRunRecord, now: datetime) -> None:
    counts = run.counts or {}
    done = set(counts.get("accounts_done") or [])
    failed = counts.get("accounts_failed") or {}
    rows = (await session.scalars(select(_p).where(_p.run_id == run.id, _p.status.in_((eligibility.QUEUED, eligibility.RUNNING))))).all()
    for row in rows:
        company = str(row.company_id)
        row.tries, row.updated_at = (row.tries or 0) + 1, now
        if company in done:
            row.status, row.error = eligibility.DONE, None
        else:
            row.status, row.error = eligibility.FAILED, str(failed.get(company) or run.error or "No result.")[:500]
        # An older account Annie approved goes to the AE and SDR she picked, now its prospecting is over.
        await older_backlog.finish(session, row, now)


async def _settle_intent(session: AsyncSession, job: MigrationJobRecord, run: StudioRunRecord, now: datetime) -> None:
    """The Agency triage (spec 31.8). An account with no result isn't decided, and shows as failed."""
    request = run.request or {}
    await session.execute(update(_w).where(_w.queued_run_id == run.id).values(queued_run_id=None))
    wanted = {item["domain"]: item["company_id"] for item in request.get("agency", [])}
    if not wanted:
        return
    batch = await _batch_of(session, job, "Agency triage", now)
    output = ingest.parse_output((run.output or {}).get("output")) if isinstance(run.output, dict) else None
    events = [event for event in ((output or {}).get("events") or []) if isinstance(event, dict)]
    level: dict[str, tuple[bool, dict[str, Any]]] = {}
    for event in events:
        domain = root_domain(event.get("domain"))
        if domain in wanted and (domain not in level or agency.is_high(event)):
            level[domain] = (agency.is_high(event), event)
    for domain, company_id in wanted.items():
        if domain not in level:
            _bump(job, agency_no_result=1)
            continue
        high, event = level[domain]
        if high:
            company = await session.get(AccountRecord, uuid.UUID(company_id))
            if company is not None:
                await agency.to_annie(session, batch, company, domain, event, now)
                _bump(job, agency_to_annie=1)
        else:
            await agency.tag_low(session, batch, uuid.UUID(company_id), now)
            _bump(job, agency_tagged=1)


async def _settle_domains(session: AsyncSession, job: MigrationJobRecord, run: StudioRunRecord, now: datetime) -> None:
    output = ingest.parse_output(answer_in(run.output), many=True) if isinstance(run.output, dict) else None
    if output:
        batch = await _batch_of(session, job, "Unknown domains", now)
        tally = await unknown_domains.take_output(session, batch, job, run, output, now)
        _bump(job, **tally)
        # A company with a real domain now, an owner and no deal is eligible on the next pass (spec 31.9).
        earlier = await session.get(_j, M5, with_for_update=True)
        if tally["domains_written"] and earlier is not None and earlier.status == DONE:
            earlier.status, earlier.finished_at, earlier.updated_at = NOT_STARTED, None, now


async def reconcile(session: AsyncSession, state: MigrationSettingsRecord, now: datetime) -> None:
    """Take in every run that's ended since the last tick: its credits, its results, and whether anything looks wrong."""
    budgets = guards.budgets_of(state)
    ended = (await session.scalars(select(_r).where(_r.request["migration_job"].astext.in_((M6, M7, M8)), _r.status.not_in(ACTIVE_RUN_STATES), _r.counts["migration_counted"].astext.is_(None)).order_by(_r.ended_at, _r.id))).all()
    for run in ended:
        job = await session.get(_j, run.request["migration_job"], with_for_update=True)
        job.credits = guards.add_usage(job.credits or {}, run.usage)
        if job.key == M7:
            await _settle_prospecting(session, run, now)
        elif job.key == M6:
            await _settle_intent(session, job, run, now)
        else:
            await _settle_domains(session, job, run, now)
        _bump(job, runs=1)
        failed = run.status in _ENDED_FAILED
        in_a_row = int((job.cursor or {}).get("failed_in_a_row") or 0) + 1 if failed else 0
        job.cursor = {**(job.cursor or {}), "failed_in_a_row": in_a_row}
        run.counts = {**(run.counts or {}), "migration_counted": True}
        if failed:
            _bump(job, runs_failed=1)
        reason = guards.abnormal(run, budgets)
        # A run Annie approved goes beside M7, whatever state it's in, and stopping M7 is what stops those too.
        if job.status in (RUNNING, PAUSED_BUDGET) or (run.request or {}).get("older_review"):
            if reason:
                await _stop(session, job, reason, now)
            elif in_a_row >= FAILED_IN_A_ROW:
                await _stop(session, job, f"{in_a_row} batches failed in a row. The last said: {run.error or 'nothing'}", now)
    await session.commit()


async def _budget_says_go(session: AsyncSession, state: MigrationSettingsRecord, job: MigrationJobRecord, now: datetime) -> bool:
    """A reached budget pauses the job, and it carries on when the window allows (spec 31.10)."""
    reason = await guards.out_of_room(session, state, now)
    if reason:
        job.status, job.stop_reason, job.updated_at = PAUSED_BUDGET, reason, now
        return False
    if job.status == PAUSED_BUDGET:
        job.status, job.stop_reason, job.updated_at = RUNNING, None, now
    return True


async def _prospect_report(session: AsyncSession) -> dict[str, Any]:
    rows = (await session.execute(select(_p.mode, _p.status, func.count()).where(_p.detail["older_review"].astext.is_(None)).group_by(_p.mode, _p.status))).all()
    older = await session.scalar(select(func.count()).select_from(_p).where(_p.status.in_(eligibility.OLDER_WAITING))) or 0
    report = {**dict.fromkeys(eligibility.RUNS, 0), "held": 0, "older_review": older}
    for mode, status, number in rows:
        if status == eligibility.HELD:
            report["held"] += number
        elif mode in report and status != eligibility.SKIPPED:
            report[mode] += number
    return report


async def run_prospecting(session: AsyncSession, state: MigrationSettingsRecord, now: datetime) -> None:
    """M7: ten accounts to a run, three runs at a time, newest assignment first (spec 31.7). What's held stays out until it's released (spec 31.17)."""
    job = await session.get(_j, M7, populate_existing=True)
    earlier = await session.get(_j, M5, populate_existing=True)
    if job.status in (NOT_STARTED, DRY_RUN_DONE) and earlier.status == DONE:
        job.report, job.status, job.updated_at = await _prospect_report(session), DRY_RUN_DONE, now
    held = await starts.prospecting_held(session)
    if held and job.status in (RUNNING, PAUSED_BUDGET):
        # Someone's undone the import or it's running again. What's in Studio finishes, and nothing new goes.
        job.stop_reason, job.updated_at = held, now
    if earlier.status != DONE or held or not _can_go(state.prospecting_started_at, job, now):
        await session.commit()
        return
    if not await _budget_says_go(session, state, job, now):
        await session.commit()
        return
    active = await _active(session, M7)
    slot = await queueing.usable_slot(session)
    easing = await pacing.backing_off(session, now)
    if easing and job.stop_reason != easing:
        logger.warning("M7: %s", easing)
    job.stop_reason = easing or (None if slot is not None else "Waiting: the prospecting slot has no webhook yet.")
    limit = PROSPECT_RUNS_AT_ONCE // 2 if easing else PROSPECT_RUNS_AT_ONCE
    set_aside = eligibility.set_aside(now.date())
    while slot is not None and active < limit:
        rows = (await session.execute(
            select(_p).join(AccountRecord, AccountRecord.id == _p.company_id).where(_p.status == eligibility.PLANNED, _p.mode.in_(eligibility.RUNS), _p.company_id.not_in(set_aside))
            .order_by(AccountRecord.updated_at.desc()).limit(PROSPECT_BATCH).with_for_update(skip_locked=True, of=_p)
        )).scalars().all()  # fmt: skip
        if not rows:
            break
        budgets = guards.budgets_of(state)
        run = batches.queue(session, slot, [(row.company_id, row.mode) for row in rows], now, job=M7, limits={"exa_per_account": budgets["exa_per_account"], "moltsets_records_per_account": budgets["moltsets_records_per_account_stop"]})
        await session.flush()
        for row in rows:
            row.status, row.run_id, row.updated_at = eligibility.QUEUED, run.id, now
        active += 1
        _bump(job, accounts_queued=len(rows))
    left = await session.scalar(select(func.count()).select_from(_p).where(_p.status.in_((eligibility.PLANNED, eligibility.QUEUED, eligibility.RUNNING)), _p.company_id.not_in(set_aside))) or 0
    if not left and not active and slot is not None:
        held = await session.scalar(select(func.count()).select_from(_p).where(_p.status == eligibility.HELD)) or 0
        if held:
            # Part 1 is over. The job isn't, and Monday's drafts needn't wait for Part 2 to start on what's ready.
            _count(job, part_1_done=True)
            job.stop_reason = f"Part 1 is done. {held} accounts are {eligibility.HELD_LABEL}."
        else:
            job.status, job.finished_at, job.updated_at = DONE, now, now
    await session.commit()


async def _agency_rows(session: AsyncSession) -> list[Any]:
    seen: dict[uuid.UUID, Any] = {}
    for row in (await session.execute(_AGENCY)).all():
        seen.setdefault(row.id, row)
    return list(seen.values())


async def _baseline_rows(session: AsyncSession) -> list[IntentWatchRecord]:
    return list((await session.scalars(select(_w).where(_w.segment.in_(("active", "hot")), _w.queued_run_id.is_(None)).order_by(_w.last_checked_at.asc().nulls_first(), _w.domain).limit(BASELINE_CAP))).all())


async def _watch_for(session: AsyncSession, company: Any, domain: str, now: datetime) -> IntentWatchRecord:
    row = await session.scalar(select(_w).where(_w.domain == domain))
    if row is None:
        row = _w(id=uuid.uuid4(), domain=domain, company_name=company.name, company_id=company.id, segment="warm", sweep_state={}, created_at=now, updated_at=now)
        session.add(row)
        await session.flush()
    return row


async def run_intent(session: AsyncSession, state: MigrationSettingsRecord, now: datetime) -> None:
    """M6: one check for each Agency account, then one for active and hot accounts, up to 400. Silent mode stops every message (spec 31.8)."""
    job = await session.get(_j, M6, populate_existing=True)
    first = await session.get(_j, M1, populate_existing=True)
    if first.status != DONE:
        return
    agency_rows = await _agency_rows(session)
    with_domain = [(row, root_domain(row.domain)) for row in agency_rows]
    older_rows = [(row, root_domain(row.domain)) for row in await older_review.waiting_accounts(session)]
    if job.status in (NOT_STARTED, DRY_RUN_DONE):
        job.report = {"agency": sum(1 for _, domain in with_domain if domain), "agency_unknown_domain": sum(1 for _, domain in with_domain if not domain), "older_review": sum(1 for _, domain in older_rows if domain), "baseline": len(await _baseline_rows(session)), "baseline_cap": BASELINE_CAP}
        job.status, job.updated_at = DRY_RUN_DONE, now
    if not _can_go(state.intent_started_at, job, now) or not await _budget_says_go(session, state, job, now):
        await session.commit()
        return
    slot = await _ready_slot(session, INTENT_SLOT)
    job.stop_reason = None if slot is not None else "Waiting: the intent slot has no webhook yet."
    if slot is None:
        await session.commit()
        return
    cursor = dict(job.cursor or {})
    sent = set(cursor.get("sent") or [])
    size = max(1, int(intent_schedule.settings_of(await intent_schedule.load_settings(session))["batch_items"]))
    active = await _active(session, M6)
    easing = await pacing.backing_off(session, now)
    if easing and job.stop_reason != easing:
        logger.warning("M6: %s", easing)
    job.stop_reason = easing
    limit = INTENT_RUNS_AT_ONCE // 2 if easing else INTENT_RUNS_AT_ONCE
    # Runs start in queued_at order, so each run queued here sits a microsecond after the one before: Agency checks go first.
    order = 0
    agency_left = [(row, domain) for row, domain in with_domain if domain and domain not in sent]
    while agency_left and active < limit:
        chosen, agency_left = agency_left[:size], agency_left[size:]
        watches = [await _watch_for(session, row, domain, now) for row, domain in chosen]
        run = intent_schedule.queue_run(session, slot, watches, "baseline", now + timedelta(microseconds=order))
        order += 1
        run.request = {**run.request, "migration_job": M6, "agency": [{"domain": domain, "company_id": str(row.id)} for row, domain in chosen]}
        await session.flush()
        for watch in watches:
            watch.queued_run_id = run.id
        sent |= {domain for _, domain in chosen}
        active += 1
    # Annie sorts the older accounts by what this finds (spec 31.18). They come after Agency, and don't count against the baseline's cap.
    older_left = [(row, domain) for row, domain in older_rows if domain and domain not in sent]
    while not agency_left and older_left and active < limit:
        chosen, older_left = older_left[:size], older_left[size:]
        watches = [await _watch_for(session, row, domain, now) for row, domain in chosen]
        run = intent_schedule.queue_run(session, slot, watches, "baseline", now + timedelta(microseconds=order))
        order += 1
        run.request = {**run.request, "migration_job": M6}
        await session.flush()
        for watch in watches:
            watch.queued_run_id = run.id
        sent |= {domain for _, domain in chosen}
        active += 1
    if not agency_left and not older_left:
        base_sent = int(cursor.get("baseline_sent") or 0)
        rows = [row for row in await _baseline_rows(session) if row.domain not in sent][: max(0, BASELINE_CAP - base_sent)]
        while rows and active < limit:
            chosen, rows = rows[:size], rows[size:]
            run = intent_schedule.queue_run(session, slot, chosen, "baseline", now + timedelta(microseconds=order))
            order += 1
            run.request = {**run.request, "migration_job": M6}
            await session.flush()
            for watch in chosen:
                watch.queued_run_id = run.id
            sent |= {watch.domain for watch in chosen}
            base_sent += len(chosen)
            active += 1
        cursor["baseline_sent"] = base_sent
        if not rows and not active:
            job.status, job.finished_at, job.updated_at = DONE, now, now
    job.cursor = {**cursor, "sent": sorted(sent)}
    _count(job, checks_sent=len(sent))
    await session.commit()


async def run_domains(session: AsyncSession, state: MigrationSettingsRecord, now: datetime) -> None:
    """M8: the Sourcing Qualifier's DOMAIN mode looks up each placeholder domain."""
    job = await session.get(_j, M8, populate_existing=True)
    first = await session.get(_j, M1, populate_existing=True)
    if first.status != DONE:
        return
    companies = await unknown_domains.unknown(session)
    if job.status in (NOT_STARTED, DRY_RUN_DONE):
        job.report, job.status, job.updated_at = {**(job.report or {}), "unknown_domains": len(companies)}, DRY_RUN_DONE, now
    if not _can_go(state.resourcing_started_at, job, now) or not await _budget_says_go(session, state, job, now):
        await session.commit()
        return
    slot = await _ready_slot(session, unknown_domains.SLOT)
    job.stop_reason = None if slot is not None else "Waiting: the re-research agent isn't connected yet."
    if slot is None:
        await session.commit()
        return
    cursor = dict(job.cursor or {})
    sent = set(cursor.get("sent") or [])
    left = [company for company in companies if str(company.id) not in sent]
    active = await _active(session, M8)
    while left and active < MAX_RUNS_AT_ONCE:
        chosen, left = left[: unknown_domains.BATCH_SIZE], left[unknown_domains.BATCH_SIZE :]
        await unknown_domains.queue(session, slot, chosen, now, job=M8)
        sent |= {str(company.id) for company in chosen}
        active += 1
    job.cursor = {**cursor, "sent": sorted(sent)}
    _count(job, companies_sent=len(sent))
    if not left and not active:
        job.status, job.finished_at, job.updated_at = DONE, now, now
    await session.commit()
