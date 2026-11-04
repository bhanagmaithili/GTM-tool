"""Settings for the Sales Navigator extension, and the lists of signals waiting for a person. The extension's own routes are under /api/v1."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.watchtower import config, queue, triage
from gtm.modules.watchtower.schemas import AssignSignal, Attached, Calibration, Nudged, CalibrationUpload, FillResult, SalesNavOverview, SalesNavPersonChange, SalesNavSettings, TriagePage
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.pagination import Paging
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/watchtower", tags=["watchtower"])


def _require_set_up(actor: Actor) -> None:
    if not actor.can("manage_sourcing"):
        raise Forbidden("Setting up the Sales Navigator extension isn't part of your role.")


def _require_review(actor: Actor) -> None:
    if not actor.can("review_sales_sourcing"):
        raise Forbidden("This list isn't part of your role.")


async def _overview(session: DbSession, actor: Actor) -> SalesNavOverview:
    return await config.overview(session, can_edit=actor.can("manage_sourcing"), now=utc_now_naive())


@router.get("/settings", response_model=SalesNavOverview)
async def get_salesnav_settings(session: DbSession, actor: CurrentActor) -> SalesNavOverview:
    _require_set_up(actor)
    return await _overview(session, actor)


@router.put("/settings", response_model=SalesNavOverview)
async def save_salesnav_settings(body: SalesNavSettings, session: DbSession, actor: CurrentActor) -> SalesNavOverview:
    _require_set_up(actor)
    await config.save_settings(session, actor.user_id, body, utc_now_naive())
    return await _overview(session, actor)


@router.patch("/people/{user_id}", response_model=SalesNavOverview)
async def save_salesnav_person(user_id: uuid.UUID, body: SalesNavPersonChange, session: DbSession, actor: CurrentActor) -> SalesNavOverview:
    """Turn the extension, or its saves, on or off for one person."""
    _require_set_up(actor)
    await config.save_person(session, user_id, body, utc_now_naive(), actor_id=actor.user_id)
    return await _overview(session, actor)


@router.post("/people/{user_id}/calibration", response_model=SalesNavOverview)
async def upload_salesnav_calibration(user_id: uuid.UUID, body: CalibrationUpload, session: DbSession, actor: CurrentActor) -> SalesNavOverview:
    """A calibration file someone saved from a rep's extension, for when it couldn't reach the CRM by itself."""
    _require_set_up(actor)
    await config.save_calibration(session, user_id, body.payload, utc_now_naive())
    return await _overview(session, actor)


@router.get("/people/{user_id}/calibration", response_model=Calibration)
async def get_salesnav_calibration(user_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Calibration:
    _require_set_up(actor)
    return await config.calibration_of(session, user_id)


@router.post("/fill", response_model=FillResult)
async def fill_salesnav_queues(session: DbSession, actor: CurrentActor) -> FillResult:
    """Refill every AE's list now, rather than waiting for tonight."""
    _require_set_up(actor)
    return await queue.fill(session, utc_now_naive())


@router.get("/triage", response_model=TriagePage)
async def list_signal_triage(session: DbSession, actor: CurrentActor, paging: Paging, which: triage.TriageList = "candidate") -> TriagePage:
    """New account candidates from Signado, Sales Navigator signals that match nothing, or what was assigned from them this week."""
    _require_review(actor)
    return await triage.listed(session, which, paging.limit, paging.offset, utc_now_naive())


@router.post("/triage/{signal_id}/attach", response_model=Attached)
async def attach_signal_triage(signal_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Attached:
    """Add as account's last step: moves a new account candidate onto its account. 404 "Not in the CRM yet." until the company's been added."""
    _require_review(actor)
    return await triage.attach(session, signal_id)


@router.post("/triage/{signal_id}/assign", response_model=Attached)
async def assign_signal_triage(signal_id: uuid.UUID, body: AssignSignal, session: DbSession, actor: CurrentActor) -> Attached:
    """Give a waiting signal's account an AE and SDR, for whoever can use the Signals tab. The owners are written within a minute, as the
    Account Backlog's are (prospects follow, the reps are told), and the signal goes to them. 404 "Not in the CRM yet." until the company's been added."""
    _require_review(actor)
    return await triage.assign(session, signal_id, body.ae_id, body.sdr_id, actor.name, utc_now_naive())


@router.post("/triage/{signal_id}/nudge", response_model=Nudged)
async def nudge_signal_owners(signal_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Nudged:
    """Tell the account's AE and SDR to look at this signal. Once a day each."""
    _require_review(actor)
    return await triage.nudge(session, signal_id, actor.name, utc_now_naive())


@router.post("/triage/{signal_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
async def dismiss_signal_triage(signal_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _require_review(actor)
    await triage.dismiss(session, signal_id)
