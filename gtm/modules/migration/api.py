"""Settings → Migration. Admins only."""
from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, File, Form, Query, UploadFile

from gtm.modules.migration import agency, older_backlog, older_review, service, sheet_service
from gtm.modules.migration.schemas import ApproveOlderAccounts, ExistingFolder, ExistingImport, LinkedInSetup, MapRow, MigrationOverview, MigrationSettingsChange, OlderAccounts, OlderAccountsApproved, ProspectingEstimate, RevisitAgencyAccount, SheetPreview, SheetResult, SnapshotConfirm, StartRun
from gtm.modules.migration.sheets import MAX_BYTES
from gtm.modules.sourcing.schemas import BacklogUnderway
from gtm.platform.errors import Unprocessable
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/migration", tags=["migration"])


@router.get("", response_model=MigrationOverview)
async def get_migration(session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.overview(session, actor)


@router.post("/snapshot", response_model=MigrationOverview)
async def confirm_migration_snapshot(body: SnapshotConfirm, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    """Says the snapshot exists, and lets the CRM-only jobs start."""
    return await service.confirm_snapshot(session, actor, body, utc_now_naive())


@router.post("/start/{which}", response_model=MigrationOverview)
async def start_migration_run(which: str, session: DbSession, actor: CurrentActor, body: StartRun | None = None) -> MigrationOverview:
    """Rakesh only: intent (M6), resourcing (M8) or prospecting (M7). Prospecting also needs existing data imported first (spec 31.16), and can hold accounts by owner (spec 31.17)."""
    return await service.start_run(session, actor, which, utc_now_naive(), body)


@router.get("/estimate", response_model=ProspectingEstimate)
async def get_migration_estimate(session: DbSession, actor: CurrentActor, hold: list[uuid.UUID] = Query(default=[], description="People whose accounts would be held.")) -> ProspectingEstimate:
    """Part 1 and the held accounts side by side, for a hold list that hasn't been saved. Changes nothing."""
    return await service.estimate_with(session, actor, hold)


@router.post("/replan", response_model=MigrationOverview)
async def replan_migration(session: DbSession, actor: CurrentActor) -> MigrationOverview:
    """Rakesh only: eligibility looks again at accounts that have changed. What's done or under way stays."""
    return await service.replan(session, actor, utc_now_naive())


@router.post("/release-held", response_model=MigrationOverview)
async def release_held_accounts(session: DbSession, actor: CurrentActor) -> MigrationOverview:
    """Rakesh only: Part 2. What was held goes to prospecting (spec 31.17)."""
    return await service.release_held(session, actor, utc_now_naive())


@router.put("/settings", response_model=MigrationOverview)
async def change_migration_settings(body: MigrationSettingsChange, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.change_settings(session, actor, body, utc_now_naive())


@router.post("/jobs/{key}/stop", response_model=MigrationOverview)
async def stop_migration_job(key: str, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.stop(session, actor, key, utc_now_naive())


@router.post("/jobs/{key}/resume", response_model=MigrationOverview)
async def resume_migration_job(key: str, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.resume(session, actor, key, utc_now_naive())


@router.post("/batches/{batch_id}/undo", response_model=MigrationOverview)
async def undo_migration_batch(batch_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.undo_batch(session, actor, batch_id, utc_now_naive())


@router.post("/sheets-in", response_model=MigrationOverview)
async def say_sheets_are_in(session: DbSession, actor: CurrentActor) -> MigrationOverview:
    """The first pass of sheets is done, so the dedupe can start."""
    return await service.sheets_are_in(session, actor, utc_now_naive())


async def _read(file: UploadFile) -> bytes:
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise Unprocessable("That file's over 25 MB.")
    return data


@router.post("/sheets/preview", response_model=SheetPreview)
async def preview_rep_sheet(actor: CurrentActor, file: UploadFile = File(...)) -> SheetPreview:
    """What's in a sheet and which column looks like what. Nothing's kept."""
    return sheet_service.preview(actor, file.filename or "sheet", await _read(file))


@router.post("/sheets/import", response_model=SheetResult)
async def import_rep_sheet(session: DbSession, actor: CurrentActor, file: UploadFile = File(...), rep_id: uuid.UUID = Form(...), mappings: str = Form(..., description="JSON: for each tab to import, each header and the field it holds.")) -> SheetResult:
    """Rows become contacts on companies already in the CRM. The file isn't kept."""
    try:
        parsed = json.loads(mappings)
    except ValueError as error:
        raise Unprocessable("That column mapping can't be read.") from error
    if not isinstance(parsed, dict):
        raise Unprocessable("That column mapping can't be read.")
    return await sheet_service.import_sheet(session, actor, file.filename or "sheet", await _read(file), rep_id, parsed, utc_now_naive())


@router.post("/unmatched/{row_id}/map", response_model=MigrationOverview)
async def map_unmatched_row(row_id: uuid.UUID, body: MapRow, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await sheet_service.map_row(session, actor, row_id, body.company_id, utc_now_naive())


@router.post("/unmatched/{row_id}/retry", response_model=MigrationOverview)
async def retry_unmatched_row(row_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await sheet_service.retry_row(session, actor, row_id, utc_now_naive())


@router.post("/unmatched/{row_id}/discard", response_model=MigrationOverview)
async def discard_unmatched_row(row_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await sheet_service.discard_row(session, actor, row_id, utc_now_naive())


@router.post("/accounts/{company_id}/retry", response_model=MigrationOverview)
async def retry_migration_account(company_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.retry_account(session, actor, company_id, utc_now_naive())


@router.post("/domains/{company_id}/accept", response_model=MigrationOverview)
async def accept_migration_domain(company_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.accept_domain(session, actor, company_id, utc_now_naive())


@router.post("/agency/{row_id}/ignore", status_code=204)
async def ignore_agency_account(row_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await agency.ignore(session, actor, row_id, utc_now_naive())


@router.post("/agency/{row_id}/revisit", status_code=204)
async def revisit_agency_account(row_id: uuid.UUID, body: RevisitAgencyAccount, session: DbSession, actor: CurrentActor) -> None:
    await agency.revisit(session, actor, row_id, body.on, utc_now_naive())


@router.get("/older-accounts", response_model=OlderAccounts)
async def list_older_accounts(session: DbSession, actor: CurrentActor) -> OlderAccounts:
    return await older_review.listing(session, actor, utc_now_naive().date())


@router.post("/older-accounts/approve", response_model=OlderAccountsApproved)
async def approve_older_accounts(body: ApproveOlderAccounts, session: DbSession, actor: CurrentActor) -> OlderAccountsApproved:
    return await older_review.approve(session, actor, body.company_ids, utc_now_naive())


@router.post("/older-accounts/{company_id}/not-now", status_code=204)
async def older_account_not_now(company_id: uuid.UUID, body: RevisitAgencyAccount, session: DbSession, actor: CurrentActor) -> None:
    await older_review.not_now(session, actor, company_id, body.on, utc_now_naive())


@router.post("/older-accounts/{company_id}/drop", status_code=204)
async def drop_older_account(company_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await older_review.drop(session, actor, company_id, utc_now_naive())


@router.put("/linkedin", response_model=MigrationOverview)
async def save_migration_linkedin(body: LinkedInSetup, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.save_linkedin(session, actor, body, utc_now_naive())


@router.post("/existing-folder", response_model=MigrationOverview)
async def read_existing_data_folder(body: ExistingFolder, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    """The Drive folder for M2b. The worker lists what's in it on its next tick (spec 31.16)."""
    return await service.read_existing_folder(session, actor, body, utc_now_naive())


@router.post("/existing-folder/import", response_model=MigrationOverview)
async def import_existing_data_folder(body: ExistingImport, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.import_existing_folder(session, actor, body, utc_now_naive())


@router.post("/stop-all", response_model=MigrationOverview)
async def stop_all_migration_jobs(session: DbSession, actor: CurrentActor) -> MigrationOverview:
    """The first step of a rollback. Each job can be resumed on its own afterwards."""
    return await service.stop_all(session, actor, utc_now_naive())


@router.post("/older-accounts/{company_id}/nudge", response_model=older_backlog.OwnersNudged)
async def nudge_older_account_owners(company_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> older_backlog.OwnersNudged:
    """Annie's Nudge: the account's current AE and SDR are told to look again, with its signal. Owners don't change; one who has left is named."""
    return await older_review.nudge(session, actor, company_id, utc_now_naive())


@router.post("/older-accounts/backlog/{backlog_id}/owners", response_model=BacklogUnderway)
async def choose_owners_after_prospecting(backlog_id: uuid.UUID, body: older_backlog.OwnersAfterProspecting, session: DbSession, actor: CurrentActor) -> BacklogUnderway:
    """While an approved older account's prospecting runs: who it goes to when it finishes. Nothing moves yet."""
    return await older_backlog.choose(session, actor, backlog_id, body, utc_now_naive())
