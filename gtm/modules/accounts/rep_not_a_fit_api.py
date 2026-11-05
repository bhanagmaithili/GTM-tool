"""A rep marking a whole account Not a fit, and Annie's "Marked not a fit by reps" (P0, 4 Nov)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.accounts import rep_not_a_fit
from gtm.modules.accounts.not_a_fit import NotAFitResult
from gtm.modules.accounts.rep_not_a_fit import Marked, Reassigned, ReassignIn, RepNotAFitIn, RepNotAFitItem, RepNotAFitManyIn, RepNotAFitPreview
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post("/{account_id}/rep-not-a-fit", response_model=Marked)
async def mark_account_not_a_fit_by_rep(account_id: uuid.UUID, body: RepNotAFitIn, session: DbSession, actor: CurrentActor) -> Marked:
    """The account's AE or SDR says the whole account isn't a fit: its people are rejected and their steps held, no campaign ends, and it waits for Annie."""
    return await rep_not_a_fit.mark(session, actor, account_id, body, utc_now_naive())


@router.post("/rep-not-a-fit", response_model=NotAFitResult)
async def mark_accounts_not_a_fit_by_rep(body: RepNotAFitManyIn, session: DbSession, actor: CurrentActor) -> NotAFitResult:
    """The Accounts list's "Mark not fit" for the picked accounts, each with the same rules as one: their own AE or SDR or a reviewer, never one with a live deal."""
    return await rep_not_a_fit.mark_many(session, actor, body, utc_now_naive())


@router.get("/{account_id}/rep-not-a-fit", response_model=RepNotAFitPreview)
async def preview_account_not_a_fit_by_rep(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> RepNotAFitPreview:
    """How many people it would reject, and how many also come out of Instantly."""
    return await rep_not_a_fit.preview(session, actor, account_id)


@router.get("/rep-not-a-fit", response_model=list[RepNotAFitItem])
async def list_rep_not_a_fit(session: DbSession, actor: CurrentActor) -> list[RepNotAFitItem]:
    return await rep_not_a_fit.listing(session, actor)


@router.post("/rep-not-a-fit/{row_id}/reassign", response_model=Reassigned)
async def reassign_rep_not_a_fit(row_id: uuid.UUID, body: ReassignIn, session: DbSession, actor: CurrentActor) -> Reassigned:
    return await rep_not_a_fit.reassign(session, actor, row_id, body, utc_now_naive())


@router.post("/rep-not-a-fit/{row_id}/drop", status_code=204)
async def drop_rep_not_a_fit(row_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await rep_not_a_fit.drop(session, actor, row_id, utc_now_naive())
