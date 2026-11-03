"""What a move needs, reading the notes, asking the Head of Sales, and an AE's pending deals. The move itself is the deals API's."""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import record
from gtm.modules.deals.models import DealRecord
from gtm.modules.meddpicc import digest, evidence, readiness, requests
from gtm.modules.meddpicc.schemas import AskToMove, Decline, ItemCheck, PendingDeal, PendingDeals, Readiness, StageRequestView
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["meddpicc"])


async def _view(session: AsyncSession, actor: Actor, deal: DealRecord, stage: str | None, read_note: str | None = None) -> Readiness:
    gates = await readiness.load(session)
    to = stage or deal.stage
    if to not in gates.labels:
        raise Unprocessable(f"{to} isn't one of the pipeline's stages.")
    exempt = readiness.exempt(gates, deal.stage, to) if to != deal.stage else not gates.watched(to)
    items = [] if exempt else readiness.check(deal.qualification, readiness.needs(gates, to))
    waiting = (await requests.waiting(session, [deal.id])).get(deal.id)
    approver = requests.may_approve(actor.role)
    ready = all(item.ok for item in items)
    return Readiness(
        stage=to, stage_label=gates.label(to), exempt=exempt, ready=ready, read_at=readiness.read_of(deal.qualification)[0], read_note=read_note,
        items=[ItemCheck(key=i.key, label=i.label, needed=i.needed, level=i.level, supports=i.supports, why=i.why, state=i.state, problem=None if i.ok else i.problem()) for i in items],
        request=await requests.view(session, waiting, gates) if waiting else None,
        can_ask=not ready and not approver and waiting is None and to != deal.stage and actor.user_id in (deal.assigned_to_id, deal.sdr_id),
        can_move_anyway=not ready and approver and to != deal.stage, can_approve=approver and waiting is not None,
    )  # fmt: skip


async def _deal(session: AsyncSession, deal_id: uuid.UUID) -> DealRecord:
    await record.require_deal(session, deal_id)
    return await session.get(DealRecord, deal_id, populate_existing=True)


@router.get("/deals/{deal_id}/readiness", response_model=Readiness)
async def get_deal_readiness(deal_id: uuid.UUID, session: DbSession, actor: CurrentActor, stage: str | None = None) -> Readiness:
    """What moving the deal to ``stage`` asks (its own stage when left out), and where the AE's levels and the notes stand on each."""
    return await _view(session, actor, await _deal(session, deal_id), stage)


@router.post("/deals/{deal_id}/meddpicc/read", response_model=Readiness)
async def read_deal_notes(deal_id: uuid.UUID, session: DbSession, actor: CurrentActor, stage: str | None = None) -> Readiness:
    """Have Beacon AI read the deal's notes now, if they've changed since the last read, then say where the move stands."""
    deal = await _deal(session, deal_id)
    note = await evidence.read(session, deal, utc_now_naive(), user_id=actor.user_id)
    await session.commit()
    return await _view(session, actor, await _deal(session, deal_id), stage, note)


@router.post("/deals/{deal_id}/stage-requests", response_model=StageRequestView)
async def ask_to_move(deal_id: uuid.UUID, body: AskToMove, session: DbSession, actor: CurrentActor) -> StageRequestView:
    """Ask the Head of Sales to let a move through that's short of what its stage asks."""
    row = await requests.ask(session, user_id=actor.user_id, role=actor.role, deal=await _deal(session, deal_id), to_stage=body.to_stage, reason=body.reason, now=utc_now_naive())
    await session.commit()
    return await requests.view(session, row, await readiness.load(session))


@router.post("/stage-requests/{request_id}/decline", response_model=StageRequestView)
async def decline_move(request_id: uuid.UUID, body: Decline, session: DbSession, actor: CurrentActor) -> StageRequestView:
    """The deal stays where it is, and its AE is told what to do first. Approving is the move itself, through the deals API."""
    row = await requests.decline(session, user_id=actor.user_id, role=actor.role, request_id=request_id, note=body.note, now=utc_now_naive())
    await session.commit()
    return await requests.view(session, row, await readiness.load(session))


@router.post("/stage-requests/{request_id}/withdraw", response_model=StageRequestView)
async def withdraw_move(request_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> StageRequestView:
    row = await requests.withdraw(session, user_id=actor.user_id, role=actor.role, request_id=request_id, now=utc_now_naive())
    await session.commit()
    return await requests.view(session, row, await readiness.load(session))


@router.get("/meddpicc/pending", response_model=PendingDeals)
async def list_pending_meddpicc(session: DbSession, actor: CurrentActor, owner: uuid.UUID | None = None) -> PendingDeals:
    """An AE's deals whose MEDDPICC is behind their stage (yours when no one's named), as the morning reminder lists them."""
    gates = await readiness.load(session)
    found = (await digest.pending_by_owner(session, gates)).get(owner or actor.user_id, [])
    return PendingDeals(deals=[PendingDeal(id=deal.id, name=deal.name, stage=deal.stage, stage_label=gates.label(deal.stage), missing=[item.problem() for item in short]) for deal, short in found])
