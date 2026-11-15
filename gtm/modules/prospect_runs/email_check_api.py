"""Checking an email before it's sent: from Review & send, the prospect page and a campaign's People tab (spec 38)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.prospect_runs import email_check
from gtm.modules.prospect_runs.email_schemas import EmailCheck, FlaggedPeople, FlaggedStarted
from gtm.modules.sourcing import runs
from gtm.platform import view_as
from gtm.platform.auth import CurrentActor, CurrentActorMayWriteWhileViewingAs
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/email-check", tags=["email-check"])


@router.get("/contacts/{contact_id}", response_model=EmailCheck)
async def get_email_check(contact_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EmailCheck:
    return await email_check.view(session, actor, contact_id, utc_now_naive())


@router.post("/contacts/{contact_id}", response_model=EmailCheck, status_code=status.HTTP_202_ACCEPTED)
async def start_email_check(contact_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EmailCheck:
    """Look the address up now, in seconds rather than at the next tick. An address checked in the last 90 days gets that answer again, and costs nothing."""
    view_as.admin_only(actor, view_as.VALIDATE_ADMINS)  # Admins only, and an admin viewing as a rep (15 Nov).
    now = utc_now_naive()
    run = await email_check.start(session, actor, contact_id, now)
    if run is not None and (claimed := await runs._claim(session, run.id, "queued")) is not None:
        await runs._start(session, claimed, runs.studio_client(), now)
        await session.commit()
    return await email_check.view(session, actor, contact_id, now)


@router.post("/contacts/{contact_id}/use-suggested", response_model=EmailCheck)
async def take_suggested_email(contact_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EmailCheck:
    return await email_check.use_suggested(session, actor, contact_id, utc_now_naive())


@router.post("/contacts/{contact_id}/keep-old", response_model=EmailCheck)
async def keep_old_email(contact_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EmailCheck:
    return await email_check.keep_old(session, actor, contact_id, utc_now_naive())


@router.post("/contacts/{contact_id}/send-anyway", response_model=EmailCheck)
async def send_to_email_anyway(contact_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EmailCheck:
    return await email_check.send_anyway(session, actor, contact_id, utc_now_naive())


@router.post("/contacts/{contact_id}/skip-person", response_model=EmailCheck)
async def skip_moved_person(contact_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EmailCheck:
    """They've moved, so their campaign ends."""
    return await email_check.skip_person(session, actor, contact_id, utc_now_naive())


@router.get("/sequences/{sequence_id}", response_model=FlaggedPeople)
async def get_flagged_emails(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FlaggedPeople:
    return await email_check.flagged(session, actor, sequence_id, utc_now_naive())


@router.post("/sequences/{sequence_id}", response_model=FlaggedStarted, status_code=status.HTTP_202_ACCEPTED)
async def check_flagged_emails(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActorMayWriteWhileViewingAs) -> FlaggedStarted:
    """Validate flagged emails: everyone flagged, with no limit, in batches of 50 behind the scenes."""
    view_as.admin_only(actor, view_as.VALIDATE_ADMINS)  # Admins only, and an admin viewing as a rep (15 Nov).
    return await email_check.check_flagged(session, actor, sequence_id, utc_now_naive())
