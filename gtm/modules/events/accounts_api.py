"""The event page's pre-event pieces: the account list and its import, owners, sequences, and the booth schedule.

Anyone can read. Changing needs ``manage_event_accounts`` (marketing by default). Reps (``work_event_leads``) also start sequences for their own accounts.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, status

from gtm.modules.accounts import segment
from gtm.modules.events import accounts_booth as booth
from gtm.modules.events import accounts_fit as fit
from gtm.modules.events import accounts_import as imports
from gtm.modules.events import accounts_import_split as import_split
from gtm.modules.events import accounts_new_companies_api as new_companies_api
from gtm.modules.events import accounts_review_api as review_api
from gtm.modules.events import accounts_sequence_preview as sequence_preview
from gtm.modules.events import accounts_sequences as sequences
from gtm.modules.events import accounts_service as service
from gtm.modules.events.accounts_schemas import (
    AccountList, AccountsSettings, FitSummary, SlotRunStarted, BoothSchedule, BoothSlot, ImportDone, ImportIn, ImportPreview, LinkIn, OwnerChange, SequenceStarted, SequenceStartIn, SequencePreview, EventSequence, BoothSlotBook, BoothSlotChange, BoothSlotIn,
)
from sqlalchemy import select

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events.accounts_models import EventFitRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform import workspace
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/events", tags=["event accounts"])
router.include_router(review_api.router)
router.include_router(new_companies_api.router)
CAPABILITY = "manage_event_accounts"


def _may_edit(actor: Actor) -> None:
    if not actor.can(CAPABILITY):
        raise Forbidden("Running an event's account list isn't part of your role.")


def _may_work(actor: Actor) -> None:
    if not (actor.can(CAPABILITY) or actor.can("work_event_leads")):
        raise Forbidden("Working an event's accounts isn't part of your role.")


def _may_run_studio(actor: Actor) -> None:
    if not actor.can("manage_sourcing"):
        raise Forbidden("Starting a Studio run isn't part of your role.")


@router.get("/settings/accounts", response_model=AccountsSettings)
async def get_event_account_settings(session: DbSession, _actor: CurrentActor) -> AccountsSettings:
    return await service.settings_of(session)


@router.put("/settings/accounts", response_model=AccountsSettings)
async def put_event_account_settings(body: AccountsSettings, session: DbSession, actor: CurrentActor) -> AccountsSettings:
    if not actor.can("manage_sourcing"):
        raise Forbidden("Setting up events isn't part of your role.")
    return await service.save_settings(session, actor.user_id, body)


@router.get("/{event_id}/accounts", response_model=AccountList)
async def list_event_accounts(
    event_id: uuid.UUID, session: DbSession, actor: CurrentActor, group: str | None = Query(None, description="Only this group."),
    abm_tier: list[segment.TierValue] = Query([], description="Only accounts on this ABM tier; __empty__ = not on the hunt list."),
    segment_motion: list[segment.SegmentValue] = Query([], alias="segment", description="Only accounts in this segment (the account's Sales motion); __empty__ = not set."),
) -> AccountList:
    return await service.list_accounts(session, event_id, can_edit=actor.can(CAPABILITY), group=group, viewer_id=actor.user_id, abm_tiers=tuple(abm_tier), segments=tuple(segment_motion))


@router.post("/{event_id}/accounts/import/preview", response_model=ImportPreview)
async def preview_event_account_import(event_id: uuid.UUID, body: ImportIn, session: DbSession, actor: CurrentActor) -> ImportPreview:
    """The dry run: what the import would add and every row it would hold back. It writes nothing, and never creates an account."""
    _may_edit(actor)
    planned = await imports.plan(session, event_id, body)
    preview = imports.preview_of(planned)
    preview.split = await import_split.split_of(session, planned)
    return preview


@router.post("/{event_id}/accounts/import", response_model=ImportDone, status_code=status.HTTP_201_CREATED)
async def commit_event_account_import(event_id: uuid.UUID, body: ImportIn, session: DbSession, actor: CurrentActor) -> ImportDone:
    _may_edit(actor)
    return await imports.commit(session, event_id, body, actor.user_id)


@router.post("/{event_id}/accounts/from-sweep", response_model=ImportDone)
async def add_event_accounts_from_sweep(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ImportDone:
    """Put the companies the participation sweep found on the list."""
    _may_edit(actor)
    added = await service.add_from_sweep(session, event_id, actor.user_id, approved=actor.can("approve_event_accounts"))
    return ImportDone(import_id=uuid.UUID(int=0), added=added, already_there=0, unmatched=0, sent_to_review=0 if actor.can("approve_event_accounts") else added)


@router.put("/{event_id}/accounts/{row_id}/owners", status_code=status.HTTP_204_NO_CONTENT)
async def set_event_account_owners(event_id: uuid.UUID, row_id: uuid.UUID, body: OwnerChange, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    await service.set_owners(session, event_id, row_id, body)


@router.put("/{event_id}/accounts/{row_id}/match", status_code=status.HTTP_204_NO_CONTENT)
async def match_event_account(event_id: uuid.UUID, row_id: uuid.UUID, body: LinkIn, session: DbSession, actor: CurrentActor) -> None:
    """A person decides which existing account a company on the list is."""
    _may_edit(actor)
    await service.link_account(session, event_id, row_id, body.account_id)


@router.get("/{event_id}/sequences", response_model=list[EventSequence])
async def list_event_sequences(event_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[EventSequence]:
    await service.event_of(session, event_id)
    return await sequences.listing(session, event_id)


@router.post("/{event_id}/sequences", response_model=SequenceStarted, status_code=status.HTTP_201_CREATED)
async def start_event_sequence(event_id: uuid.UUID, body: SequenceStartIn, session: DbSession, actor: CurrentActor) -> SequenceStarted:
    """Start a reviewed sequence for one group's people. Nothing sends: every step waits for the rep."""
    _may_edit(actor)
    return await sequences.start(session, actor, event_id, body)


@router.post("/{event_id}/sequences/mine", response_model=SequenceStarted, status_code=status.HTTP_201_CREATED)
async def start_my_event_sequence(event_id: uuid.UUID, body: SequenceStartIn, session: DbSession, actor: CurrentActor) -> SequenceStarted:
    """A rep starts a reviewed sequence for their own event accounts (named in account_ids). Same reviewed enrol path; every step waits for the rep."""
    _may_work(actor)
    return await sequences.start(session, actor, event_id, body, own_only=True)


@router.post("/{event_id}/sequences/preview", response_model=SequencePreview)
async def preview_event_sequence(event_id: uuid.UUID, body: SequenceStartIn, session: DbSession, actor: CurrentActor) -> SequencePreview:
    """Who a group start would pick and who is left out and why. Read-only: nothing is enrolled."""
    _may_edit(actor)
    return await sequence_preview.preview(session, actor, event_id, body)


@router.post("/{event_id}/sequences/mine/preview", response_model=SequencePreview)
async def preview_my_event_sequence(event_id: uuid.UUID, body: SequenceStartIn, session: DbSession, actor: CurrentActor) -> SequencePreview:
    """The same look for a rep's own accounts, with the same own-accounts rule as the start."""
    _may_work(actor)
    return await sequence_preview.preview(session, actor, event_id, body, own_only=True)


@router.get("/{event_id}/booth", response_model=BoothSchedule)
async def get_event_booth(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> BoothSchedule:
    return await booth.schedule(session, event_id, can_edit=actor.can(CAPABILITY))


@router.get("/{event_id}/booth/unconfirmed", response_model=list[BoothSlot])
async def list_event_booth_unconfirmed(event_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[BoothSlot]:
    """Booked booth meetings nobody has confirmed, once the event is within two days (or the days set in Settings → Events)."""
    return await booth.unconfirmed(session, event_id)


@router.post("/{event_id}/booth", response_model=BoothSchedule, status_code=status.HTTP_201_CREATED)
async def add_event_booth_time(event_id: uuid.UUID, body: BoothSlotIn, session: DbSession, actor: CurrentActor) -> BoothSchedule:
    _may_edit(actor)
    await booth.create(session, event_id, actor.user_id, body)
    return await booth.schedule(session, event_id, can_edit=True)


@router.patch("/{event_id}/booth/{slot_id}", status_code=status.HTTP_204_NO_CONTENT)
async def change_event_booth_time(event_id: uuid.UUID, slot_id: uuid.UUID, body: BoothSlotChange, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    await booth.change(session, event_id, slot_id, body)


@router.delete("/{event_id}/booth/{slot_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_event_booth_time(event_id: uuid.UUID, slot_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    await booth.remove_open(session, event_id, slot_id)


@router.post("/{event_id}/booth/{slot_id}/book", response_model=BoothSchedule)
async def book_event_booth_time(event_id: uuid.UUID, slot_id: uuid.UUID, body: BoothSlotBook, session: DbSession, actor: CurrentActor) -> BoothSchedule:
    """Book a booth meeting into a time. It is an event meeting, so no deal is made from it."""
    _may_edit(actor)
    await booth.book(session, event_id, slot_id, actor.user_id, body)
    return await booth.schedule(session, event_id, can_edit=True)


@router.post("/{event_id}/booth/{slot_id}/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def confirm_event_booth_meeting(event_id: uuid.UUID, slot_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    await booth.confirm(session, event_id, slot_id)


async def _named(session: DbSession, accounts: list[dict]) -> list[dict]:
    """Each scored account with its name beside the id the agent used, so the panel can list the best ones by name. Read only: the stored answer is not changed."""
    ids = []
    for item in accounts:
        try:
            ids.append(uuid.UUID(str(item.get("company_id"))))
        except ValueError:
            continue
    names = dict((await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_(ids)))).tuples().all()) if ids else {}
    out = []
    for item in accounts:
        try:
            name = names.get(uuid.UUID(str(item.get("company_id"))))
        except ValueError:
            name = None
        out.append({**item, "name": item.get("name") or name})
    return out


@router.get("/{event_id}/fit", response_model=FitSummary)
async def get_event_fit(event_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> FitSummary:
    await service.event_of(session, event_id)
    row = await session.scalar(select(EventFitRecord).where(EventFitRecord.event_id == event_id, workspace.mine(EventFitRecord.workspace, session)))
    slot = await session.get(StudioJobSlotRecord, fit.FIT_SLOT)
    ready = slot is not None and slot.ready
    last = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == fit.FIT_SLOT, StudioRunRecord.request["event_id"].astext == str(event_id)).order_by(StudioRunRecord.queued_at.desc()).limit(1))).first()
    running = last is not None and last.status in ACTIVE_RUN_STATES
    progress = {"running": running, "parts_done": int((last.request or {}).get("chunk") or 0) if running else 0, "parts_total": int((last.request or {}).get("chunks") or 1) if running else 0, "run_status": last.status if last else None, "run_error": last.error if last else None}
    if row is None:
        return FitSummary(event_id=event_id, scored=False, slot_ready=ready, **progress)
    return FitSummary(event_id=event_id, scored=True, scored_at=row.scored_at, summary=row.summary, accounts=await _named(session, row.accounts or []), recommendation=row.recommendation, slot_ready=ready, **progress)


@router.post("/{event_id}/fit/run", response_model=SlotRunStarted, status_code=status.HTTP_202_ACCEPTED)
async def score_event_fit(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SlotRunStarted:
    """DEPRECATED (retired for the fit check: the UI calls POST /{event_id}/fit-check/run instead; kept until nothing else calls it). Ask Studio how well the event's participants fit. Off until the events.fit_score slot is set up."""
    _may_run_studio(actor)
    run = await fit.queue_fit(session, await service.event_of(session, event_id), utc_now_naive(), started_by=actor.user_id)
    await session.commit()
    return SlotRunStarted(run_id=run.id)


@router.post("/{event_id}/not-attending/run", response_model=SlotRunStarted, status_code=status.HTTP_202_ACCEPTED)
async def rank_event_not_attending(event_id: uuid.UUID, session: DbSession, actor: CurrentActor, region: str | None = Query(None), passes_left: int | None = Query(None, ge=0)) -> SlotRunStarted:
    """Ask Studio which companies that are not going should be. Off until the events.not_attending_rank slot is set up."""
    _may_run_studio(actor)
    run = await fit.queue(session, await service.event_of(session, event_id), fit.RANK_SLOT, utc_now_naive(), started_by=actor.user_id, extra={"region": region, "passes_left": passes_left})
    await session.commit()
    return SlotRunStarted(run_id=run.id)
