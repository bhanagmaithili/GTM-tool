"""Spend against campaign caps (/marketing/campaigns/spend) and budget moves (/marketing/budget-moves)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.marketing_briefs import budget_service as service
from gtm.modules.marketing_briefs.budget_schemas import MarketingBudgetMove, MarketingBudgetMoveList, MarketingBudgetMoveWrite, MarketingSpendList
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing", tags=["marketing-budget"])


@router.get("/campaigns-spend", response_model=MarketingSpendList)
async def marketing_campaign_spend(session: DbSession, actor: CurrentActor) -> MarketingSpendList:
    """Ad spend from the LinkedIn and Reddit exports against each campaign's cap, in the campaign's currency only."""
    return await service.spend(session, actor)


@router.get("/budget-moves", response_model=MarketingBudgetMoveList)
async def list_marketing_budget_moves(session: DbSession, actor: CurrentActor) -> MarketingBudgetMoveList:
    return await service.moves(session, actor)


@router.post("/budget-moves", response_model=MarketingBudgetMove, status_code=201)
async def propose_marketing_budget_move(body: MarketingBudgetMoveWrite, session: DbSession, actor: CurrentActor) -> MarketingBudgetMove:
    """Propose moving part of one campaign's cap to another. Nothing changes until an admin approves."""
    return await service.propose(session, actor, body)


@router.post("/budget-moves/{move_id}/approve", response_model=MarketingBudgetMove)
async def approve_marketing_budget_move(move_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingBudgetMove:
    """Admins only: take the amount off the first cap and add it to the second."""
    return await service.approve(session, actor, move_id)


@router.post("/budget-moves/{move_id}/drop", response_model=MarketingBudgetMove)
async def drop_marketing_budget_move(move_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingBudgetMove:
    return await service.drop(session, actor, move_id)
