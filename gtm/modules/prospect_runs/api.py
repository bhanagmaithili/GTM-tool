"""Contacts on the Account Backlog: who prospecting found, the review, and the admin's one-off backfill."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.prospect_runs import planning, queueing, review
from gtm.modules.prospect_runs.schemas import AccountContacts, AddContact, BackfillPreview, BackfillResult, ContactReview, FindStarted
from gtm.modules.prospect_runs.vocabulary import BACKFILL_GAP
from gtm.modules.sourcing.review_api import allowed_sections
from gtm.modules.sourcing.vocabulary import REVIEW_CAPABILITY
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/sourcing", tags=["sourcing"])


@router.get("/backlog/{account_id}/contacts", response_model=AccountContacts)
async def get_backlog_contacts(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> AccountContacts:
    return await review.contacts_of(session, allowed_sections(actor), account_id)


@router.post("/backlog/{account_id}/contacts", response_model=AccountContacts, status_code=201)
async def add_backlog_contact(account_id: uuid.UUID, body: AddContact, session: DbSession, actor: CurrentActor) -> AccountContacts:
    """Add someone by their LinkedIn address, say from Sales Navigator. Studio fills in the rest."""
    return await review.add_by_linkedin(session, actor, allowed_sections(actor), account_id, body.linkedin_url, utc_now_naive())


@router.patch("/backlog/{account_id}/contacts/{contact_id}", response_model=AccountContacts)
async def review_backlog_contact(account_id: uuid.UUID, contact_id: uuid.UUID, body: ContactReview, session: DbSession, actor: CurrentActor) -> AccountContacts:
    """Approve, reject (they stay out for 180 days), or change their buying role."""
    return await review.review_contact(session, actor, allowed_sections(actor), account_id, contact_id, body, utc_now_naive())


@router.post("/backlog/{account_id}/contacts/find", response_model=FindStarted, status_code=202)
async def find_backlog_contacts(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FindStarted:
    """Run prospecting on this account now, or check its people again if it's been done before."""
    return await review.find_again(session, actor, allowed_sections(actor), account_id, utc_now_naive())


def _sections_for_backfill(actor: Actor) -> set[str]:
    if not actor.can("manage_sourcing"):
        raise Forbidden("Only someone who sets up sourcing can run this.")
    return set(REVIEW_CAPABILITY)


@router.get("/prospecting/backfill", response_model=BackfillPreview)
async def get_prospecting_backfill(session: DbSession, actor: CurrentActor) -> BackfillPreview:
    sections = _sections_for_backfill(actor)
    return BackfillPreview(accounts=await planning.backfill_count(session, sections), connected=await queueing.usable_slot(session) is not None)


@router.post("/prospecting/backfill", response_model=BackfillResult, status_code=202)
async def start_prospecting_backfill(session: DbSession, actor: CurrentActor) -> BackfillResult:
    """Prospect all backlog and assigned accounts with fewer than 3 ready contacts, 20 an hour."""
    sections = _sections_for_backfill(actor)
    if await queueing.usable_slot(session) is None:
        raise Conflict("The prospecting slot is switched off or has no Studio ID.")
    queued = await planning.backfill(session, actor, sections, utc_now_naive())
    return BackfillResult(queued=queued, hours=round(queued * BACKFILL_GAP.total_seconds() / 3600, 1))
