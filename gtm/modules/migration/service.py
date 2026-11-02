"""Settings → Migration (spec 31.11): where each job stands, and the few things a person decides."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import baseline, done_means, eligibility, estimates, existing_import, guards, journal, sheets, starts, unknown_domains
from gtm.modules.migration.models import MigrationAccountPlanRecord, MigrationBatchRecord, MigrationChangeRecord, MigrationJobRecord, MigrationSettingsRecord, MigrationUnmatchedRowRecord
from gtm.modules.migration.schemas import BatchView, DoneCheckView, ExistingFolder, ExistingImport, FailedAccount, HeldAccount, JobView, LinkedInSetup, MigrationOverview, MigrationSettingsChange, ProspectingEstimate, RepSheets, SnapshotConfirm, StartRun, UnmatchedView, WaitingDomain
from gtm.modules.migration.vocabulary import DONE, DRY_RUN_DONE, JOBS, M0, M1, M2, M2B, M5, M8, M10, NOT_STARTED, PAUSED_BUDGET, PROSPECTING, RESOURCING, RUNNING, SHEETS_DUE, STOPPED, STUDIO_STARTERS
from gtm.integrations.google_workspace import file_id_of
from gtm.modules.notifications import service as notifications
from gtm.modules.notifications.events import crm_url
from gtm.modules.notifications.vocabulary import MIGRATION_STOPPED
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.secrets import seal
from gtm.platform.types import utc_now_naive

_j = MigrationJobRecord
_NOT_YET = (NOT_STARTED, DRY_RUN_DONE)
_b = MigrationBatchRecord
_u = MigrationUnmatchedRowRecord
_SHOWN_ROWS = 200
_SHOWN_BATCHES = 50


def require_admin(actor: Actor) -> None:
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


async def _reps(session: AsyncSession) -> list[RepSheets]:
    users = (await session.scalars(select(UserRecord).where(UserRecord.role.in_(("ae", "sdr")), UserRecord.is_active.is_(True)).order_by(UserRecord.name))).all()
    sheets = {row.rep_id: row for row in (await session.execute(select(_b.rep_id, func.count().label("sheets"), func.max(_b.created_at).label("last_at")).where(_b.job_key == M2, _b.status == "open", _b.rep_id.is_not(None)).group_by(_b.rep_id))).all()}
    return [RepSheets(id=user.id, name=user.name, role=user.role, sheets=sheets[user.id].sheets if user.id in sheets else 0, last_at=sheets[user.id].last_at if user.id in sheets else None, heyreach_sender_id=user.heyreach_sender_id) for user in users]


def _who(data: dict) -> str:
    return " ".join(part for part in (data.get("first_name"), data.get("last_name")) if part) or data.get("email") or "No name"


async def _unmatched(session: AsyncSession) -> tuple[list[UnmatchedView], int]:
    open_rows = select(_u).where(_u.status == "open")
    rows = (await session.scalars(open_rows.order_by(_u.created_at.desc(), _u.row_number).limit(_SHOWN_ROWS))).all()
    total = await session.scalar(select(func.count()).select_from(_u).where(_u.status == "open")) or 0
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({row.rep_id for row in rows if row.rep_id})))).all())
    return [UnmatchedView(id=row.id, file_name=row.file_name, tab=row.tab, row_number=row.row_number, rep_name=names.get(row.rep_id), who=_who(row.data or {}), company=str((row.data or {}).get("company") or (row.data or {}).get("domain") or ""), reason=row.reason) for row in rows], total


async def overview(session: AsyncSession, actor: Actor) -> MigrationOverview:
    require_admin(actor)
    row = await settings_of(session)
    jobs = {job.key: job for job in (await session.scalars(select(_j))).all()}
    views = []
    for info in JOBS:
        job = jobs[info.key]
        views.append(JobView(
            key=info.key, phase=(job.cursor or {}).get("phase") if info.key == M2B else None, label=info.label, what=info.what, needs=list(info.needs), studio=info.studio, status=job.status, counts=job.counts or {}, report=job.report or {}, credits=job.credits or {}, stop_reason=job.stop_reason, started_at=job.started_at, finished_at=job.finished_at,
            can_stop=(job.status in (RUNNING, PAUSED_BUDGET) and info.key != M2) or (info.key == M10 and job.status in _NOT_YET), can_resume=job.status == STOPPED,
        ))  # fmt: skip
    # A batch that changed nothing has nothing to undo. Jobs in one tick share a time, so the later job goes first: that's the order to undo them in.
    found = (await session.execute(
        select(_b, func.count(MigrationChangeRecord.id)).join(MigrationChangeRecord, MigrationChangeRecord.batch_id == _b.id).group_by(_b.id).order_by(_b.created_at.desc()).limit(_SHOWN_BATCHES)
    )).all()  # fmt: skip
    order = [job.key for job in JOBS]
    batches = sorted(found, key=lambda row: (row[0].created_at, order.index(row[0].job_key)), reverse=True)
    batch_views = [BatchView(id=batch.id, job_key=batch.job_key, label=batch.label, status=batch.status, counts=batch.counts or {}, changes=changes, by=await _person(session, batch.created_by_id), created_at=batch.created_at, undone_at=batch.undone_at) for batch, changes in batches]
    unmatched, unmatched_total = await _unmatched(session)
    failed = (await session.execute(select(MigrationAccountPlanRecord, AccountRecord.name).join(AccountRecord, AccountRecord.id == MigrationAccountPlanRecord.company_id).where(MigrationAccountPlanRecord.status == "failed").order_by(AccountRecord.name).limit(_SHOWN_ROWS))).all()
    waiting = (jobs[M8].report or {}).get("waiting") or []
    checks = await done_means.checks(session)
    estimate = await estimates.build(session, row)
    held = (await session.execute(
        select(MigrationAccountPlanRecord, AccountRecord.name, UserRecord.name).join(AccountRecord, AccountRecord.id == MigrationAccountPlanRecord.company_id).outerjoin(UserRecord, UserRecord.id == MigrationAccountPlanRecord.owner_id)
        .where(MigrationAccountPlanRecord.status == eligibility.HELD).order_by(AccountRecord.name).limit(_SHOWN_ROWS)
    )).all()  # fmt: skip
    return MigrationOverview(
        done_means=[DoneCheckView(key=check.key, label=check.label, ok=check.ok, detail=check.detail) for check in checks], heyreach_key_set=bool(row.heyreach_key_sealed),
        failed_accounts=[FailedAccount(company_id=plan.company_id, company=name, error=plan.error, tries=plan.tries) for plan, name in failed],
        waiting_domains=[WaitingDomain(company_id=item["company_id"], company=item.get("company") or "", domain=item["domain"], reason=item.get("reason")) for item in waiting],
        budgets=guards.budgets_of(row),
        reps=await _reps(session), unmatched=unmatched, unmatched_total=unmatched_total, sheets_in_at=row.sheets_in_at, first_pass_over=row.sheets_in_at is not None or utc_now_naive() >= SHEETS_DUE,
        jobs=views, batches=batch_views, last_tick_at=row.last_tick_at, snapshot_confirmed_at=row.snapshot_confirmed_at, snapshot_confirmed_by=await _person(session, row.snapshot_confirmed_by), snapshot_note=row.snapshot_note, starts=starts.buttons(row, jobs, actor.email), estimate=estimate, hold_choices=await starts.hold_choices(session), held_users=await starts.held_people(session, row), release_held=starts.release_button(jobs, actor.email, estimate.held.accounts), held_accounts=[HeldAccount(company_id=plan.company_id, company=company, owner=owner or "Unassigned", mode=plan.mode, status=eligibility.HELD_LABEL) for plan, company, owner in held], existing_folder_link=row.existing_folder_link, existing_fields=list(sheets.EXISTING_FIELDS),
        merge_stop_percent=row.merge_stop_percent, merge_stop_group=row.merge_stop_group, merge_stop_cross_domain=row.merge_stop_cross_domain, drafts_per_rep_per_day=row.drafts_per_rep_per_day,
    )  # fmt: skip


async def confirm_snapshot(session: AsyncSession, actor: Actor, body: SnapshotConfirm, now: datetime) -> MigrationOverview:
    """The gate on everything else: M0 records the counts, and from here the CRM-only jobs run by themselves."""
    require_admin(actor)
    row = await settings_of(session)
    if row.snapshot_confirmed_at is not None:
        raise Conflict("The snapshot's already been confirmed.")
    row.snapshot_confirmed_at, row.snapshot_confirmed_by, row.snapshot_note, row.updated_at = now, actor.user_id, body.note.strip(), now
    # Only names from code go in here.
    counts = {table: await session.scalar(text(f"SELECT count(*) FROM {table}")) for table in baseline.EXPECTED}  # noqa: S608
    first = await session.get(_j, M0, with_for_update=True)
    first.status, first.counts, first.started_at, first.finished_at, first.updated_at = DONE, counts, now, now, now
    first.report = {"baseline": baseline.compare(counts), "baseline_from": baseline.DUMP_FILE}
    second = await session.get(_j, M1, with_for_update=True)
    second.status, second.started_at, second.finished_at, second.updated_at = DONE, now, now, now
    sheets = await session.get(_j, M2, with_for_update=True)
    sheets.status, sheets.started_at, sheets.updated_at = RUNNING, now, now
    await session.commit()
    return await overview(session, actor)


async def start_run(session: AsyncSession, actor: Actor, which: str, now: datetime, body: StartRun | None = None) -> MigrationOverview:
    """Rakesh only. Prospecting has to wait for existing data, whatever the page showed when it was clicked (spec 31.16), and its hold list goes on from here (spec 31.17)."""
    require_admin(actor)
    if which not in {button[0] for button in starts.BUTTONS}:
        raise NotFound("There's no such button.")
    if actor.email.lower() not in STUDIO_STARTERS:
        raise Forbidden("Only Rakesh can start this.")
    row = await settings_of(session)
    if row.snapshot_confirmed_at is None:
        raise Conflict("Confirm the snapshot first.")
    if which == RESOURCING:
        raise Conflict(starts.RESOURCING_NOT_READY)
    if which == PROSPECTING:
        jobs = {job.key: job for job in (await session.scalars(select(_j))).all()}
        blocker = starts.prospecting_blocker(jobs)
        if blocker:
            raise Conflict(blocker)
    if starts.started_at(row, which) is None:
        starts.mark_started(row, which, actor.user_id, now)
        if which == PROSPECTING and body is not None and body.held_user_ids:
            known = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(body.held_user_ids)))).all())
            if known != set(body.held_user_ids):
                raise NotFound("That person isn't on the team.")
            row.held_user_ids = [str(user) for user in body.held_user_ids]
            await eligibility.hold(session, set(row.held_user_ids), now)
    await session.commit()
    return await overview(session, actor)


async def estimate_with(session: AsyncSession, actor: Actor, hold: list[uuid.UUID]) -> ProspectingEstimate:
    """The panel as it would stand with these people held, while Rakesh is choosing. Nothing changes."""
    require_admin(actor)
    return await estimates.build(session, await settings_of(session), {str(user) for user in hold})


async def release_held(session: AsyncSession, actor: Actor, now: datetime) -> MigrationOverview:
    """Part 2 (spec 31.17). Rakesh only, and like Start prospecting it waits for what's being imported, so nothing's paid for twice."""
    require_admin(actor)
    if actor.email.lower() not in STUDIO_STARTERS:
        raise Forbidden("Only Rakesh can release held accounts.")
    blocker = starts.prospecting_blocker({job.key: job for job in (await session.scalars(select(_j))).all()})
    if blocker:
        raise Conflict(blocker)
    if not await eligibility.release(session, now):
        raise Conflict("No accounts are held.")
    row = await settings_of(session)
    row.held_released_at, row.held_released_by, row.updated_at = now, actor.user_id, now
    await session.commit()
    return await overview(session, actor)


async def read_existing_folder(session: AsyncSession, actor: Actor, body: ExistingFolder, now: datetime) -> MigrationOverview:
    """The worker lists it on its next tick, using this person's Google account. Reading a folder starts M2b again, so prospecting waits for that too."""
    require_admin(actor)
    row = await settings_of(session)
    if row.snapshot_confirmed_at is None:
        raise Conflict("Confirm the snapshot first.")
    link = body.link.strip()
    if file_id_of(link) is None:
        raise Unprocessable("That isn't a Google Drive folder link.")
    job = await session.get(_j, M2B, with_for_update=True)
    if job.status == RUNNING and (job.cursor or {}).get("phase") == "import":
        raise Conflict("It's importing that folder now. Stop it first.")
    row.existing_folder_link, row.existing_reader_id, row.updated_at = link, actor.user_id, now
    # What's been imported stays known, so reading it again only offers new or changed files (spec 31.17).
    job.status, job.cursor, job.stop_reason, job.started_at, job.finished_at, job.updated_at = RUNNING, existing_import.read_again(job), None, job.started_at or now, None, now
    await session.commit()
    return await overview(session, actor)


async def import_existing_folder(session: AsyncSession, actor: Actor, body: ExistingImport, now: datetime) -> MigrationOverview:
    """What was checked goes in: the tabs still ticked, with their columns as confirmed. A file with a rep goes in as that rep's sheet."""
    require_admin(actor)
    job = await session.get(_j, M2B, with_for_update=True)
    if job.status != DRY_RUN_DONE:
        raise Conflict("There's no checked folder waiting to import.")
    if (job.report or {}).get("listing") != body.listing:
        raise Conflict("The folder's been read again since this page loaded. Check what it found, then import.")
    known = {item["id"] for item in (job.report or {}).get("files", []) if item.get("tabs")}
    allowed = set(sheets.EXISTING_FIELDS)
    choices = {}
    for file_id, choice in body.files.items():
        if file_id not in known:
            raise NotFound("That file isn't in the folder.")
        unknown = {field for mapping in choice.tabs.values() for field in mapping.values() if field and field not in allowed}
        if unknown:
            raise Unprocessable(f"Not a field this can import: {', '.join(sorted(unknown))}.")
        if set(choice.roles.values()) - existing_import.ROLES:
            raise Unprocessable("A tab can be imported, filled, kept for tracking, taken as accounts only or skipped.")
        if choice.tabs:
            choices[file_id] = {"rep_id": str(choice.rep_id) if choice.rep_id else None, "tabs": choice.tabs, "roles": choice.roles}
    if not choices:
        raise Unprocessable("Choose at least one tab to import.")
    job.status, job.cursor, job.updated_at = RUNNING, {**(job.cursor or {}), "phase": "import", "choices": choices}, now
    await session.commit()
    return await overview(session, actor)


async def stop(session: AsyncSession, actor: Actor, key: str, now: datetime) -> MigrationOverview:
    require_admin(actor)
    job = await session.get(_j, key, with_for_update=True)
    if job is None:
        raise NotFound("There's no such job.")
    # Monday's drafts start by themselves at their time, so someone can hold them before that.
    if job.status not in (RUNNING, PAUSED_BUDGET) and not (key == M10 and job.status in _NOT_YET):
        raise Conflict("It isn't running.")
    job.status, job.stop_reason, job.updated_at = STOPPED, f"Stopped by {actor.name}.", now
    await session.commit()
    return await overview(session, actor)


async def resume(session: AsyncSession, actor: Actor, key: str, now: datetime) -> MigrationOverview:
    require_admin(actor)
    job = await session.get(_j, key, with_for_update=True)
    if job is None:
        raise NotFound("There's no such job.")
    if job.status != STOPPED:
        raise Conflict("It isn't stopped.")
    job.status, job.stop_reason, job.updated_at = RUNNING if job.started_at else NOT_STARTED, None, now
    job.finished_at = None
    await session.commit()
    return await overview(session, actor)


async def replan(session: AsyncSession, actor: Actor, now: datetime) -> MigrationOverview:
    """Rakesh only: eligibility runs again on the next tick, for accounts that have changed since, such as one that's just got its real domain. What's done or under way is left as it is."""
    require_admin(actor)
    if actor.email.lower() not in STUDIO_STARTERS:
        raise Forbidden("Only Rakesh can start this.")
    job = await session.get(_j, M5, with_for_update=True)
    if job.status != DONE:
        raise Conflict("Eligibility is already running, or it's stopped.")
    job.status, job.counts, job.cursor, job.finished_at, job.updated_at = NOT_STARTED, {}, {}, None, now
    await session.commit()
    return await overview(session, actor)


async def undo_batch(session: AsyncSession, actor: Actor, batch_id: uuid.UUID, now: datetime) -> MigrationOverview:
    require_admin(actor)
    await journal.undo(session, batch_id, actor.user_id, now)
    batch = await session.get(_b, batch_id)
    await session.execute(update(_u).where(_u.batch_id == batch_id, _u.status == "open").values(status="discarded"))
    # A file taken back counts as new again, and rep sheets go in under their own batches.
    folder = await session.get(_j, M2B, with_for_update=True)
    existing_import.forget_batch(folder, batch_id)
    # Or the next tick would simply do it all again.
    job = await session.get(_j, batch.job_key, with_for_update=True)
    if batch.job_key != M2 and job.status in (RUNNING, DONE, PAUSED_BUDGET):
        job.status, job.stop_reason, job.finished_at, job.updated_at = STOPPED, f"{actor.name} undid a batch. Resume to run it again.", None, now
        # What it counted and how far it got went with the batch, so Resume starts it from the top.
        job.counts, job.cursor = {}, {"imported": (job.cursor or {}).get("imported")} if job.key == M2B else {}
    await session.commit()
    return await overview(session, actor)


async def change_settings(session: AsyncSession, actor: Actor, body: MigrationSettingsChange, now: datetime) -> MigrationOverview:
    require_admin(actor)
    row = await settings_of(session)
    changes = body.model_dump(exclude_unset=True)
    budgets = changes.pop("budgets", None)
    for name, value in changes.items():
        if value is not None:
            setattr(row, name, value)
    if budgets:
        unknown = set(budgets) - set(guards.DEFAULT_BUDGETS)
        if unknown or any(value < 0 for value in budgets.values()):
            raise Unprocessable("That isn't a budget this can set.")
        row.budgets = {**(row.budgets or {}), **budgets}
    row.updated_at = now
    await session.commit()
    return await overview(session, actor)


async def sheets_are_in(session: AsyncSession, actor: Actor, now: datetime) -> MigrationOverview:
    """The first pass of sheets is done, so the dedupe needn't wait for the folder or Sunday noon."""
    require_admin(actor)
    row = await settings_of(session)
    if row.snapshot_confirmed_at is None:
        raise Conflict("Confirm the snapshot first.")
    row.sheets_in_at, row.updated_at = row.sheets_in_at or now, now
    await session.commit()
    return await overview(session, actor)


async def retry_account(session: AsyncSession, actor: Actor, company_id: uuid.UUID, now: datetime) -> MigrationOverview:
    require_admin(actor)
    plan = await session.get(MigrationAccountPlanRecord, company_id, with_for_update=True)
    if plan is None or plan.status != "failed":
        raise NotFound("That account isn't waiting for a retry.")
    # One Annie approved goes back to her queue of approved runs, which M7's start button has nothing to do with (spec 31.18).
    older = bool((plan.detail or {}).get("older_review"))
    plan.status, plan.error, plan.run_id, plan.updated_at = eligibility.APPROVED if older else "planned", None, None, now
    job = await session.get(_j, "M7", with_for_update=True)
    if job.status == DONE and not older:
        job.status, job.finished_at, job.updated_at = RUNNING, None, now
    await session.commit()
    return await overview(session, actor)


async def accept_domain(session: AsyncSession, actor: Actor, company_id: uuid.UUID, now: datetime) -> MigrationOverview:
    """A domain the look-up wasn't sure of, that someone's checked. The company can be prospected on the next pass (spec 31.9)."""
    require_admin(actor)
    job = await session.get(_j, M8, with_for_update=True)
    batch = await journal.open_batch(session, M8, f"{actor.name} accepted a domain", actor.user_id, now)
    reason = await unknown_domains.accept(session, batch, job, company_id, now)
    if reason:
        raise Conflict(reason)
    earlier = await session.get(_j, M5, with_for_update=True)
    if earlier.status == DONE:
        earlier.status, earlier.finished_at, earlier.updated_at = NOT_STARTED, None, now
    await session.commit()
    return await overview(session, actor)


async def save_linkedin(session: AsyncSession, actor: Actor, body: LinkedInSetup, now: datetime) -> MigrationOverview:
    """The key's only ever read from HeyReach with, and never comes back. Blank sender IDs mean that rep does LinkedIn by hand."""
    require_admin(actor)
    row = await settings_of(session)
    if body.api_key and body.api_key.strip():
        row.heyreach_key_sealed, row.updated_at = seal(body.api_key.strip()), now
    for user_id, sender_id in body.senders.items():
        value = sender_id.strip()
        if value and not value.isdigit():
            raise Unprocessable("A HeyReach sender ID is a number.")
        user = await session.get(UserRecord, user_id)
        if user is None:
            raise NotFound("That rep isn't on the team.")
        user.heyreach_sender_id = value or None
    await session.commit()
    return await overview(session, actor)


async def stop_all(session: AsyncSession, actor: Actor, now: datetime) -> MigrationOverview:
    """The first step of a rollback (spec 31.15): nothing new starts, and Rakesh and DK hear about it."""
    require_admin(actor)
    jobs = (await session.scalars(select(_j).where(_j.status.in_((RUNNING, PAUSED_BUDGET, DRY_RUN_DONE, NOT_STARTED))).with_for_update())).all()
    stopped = [job.key for job in jobs if job.key not in (M0, M1)]
    reason = f"{actor.name} stopped all jobs."
    for job in jobs:
        if job.key not in (M0, M1):
            job.status, job.stop_reason, job.updated_at = STOPPED, reason, now
    await notifications.emit(session, MIGRATION_STOPPED, {"dedupe": f"migration-stopped:all:{now.isoformat()}", "tokens": {"job": "All jobs", "reason": f"{reason} Stopped: {', '.join(stopped) or 'nothing was running'}.", "url": crm_url("/settings/migration")}}, now)
    await session.commit()
    return await overview(session, actor)
