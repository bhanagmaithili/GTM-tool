"""Organic and AEO: /marketing/organic. The AI answers screen and the Site audit screen read and act through here. Reads: the Marketing workspace. Running an audit (it can cost Studio spend): marketing admins, like the Control panel. Nothing is sent, posted or published."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from gtm.modules.marketing_organic import refusals
from gtm.modules.marketing_organic.schemas import AiAnswersOut, BannerOut, FindingOut, GapOut, PieceMade, RunAccepted, SiteAuditOut, SlotAdded
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, Problem

router = APIRouter(prefix="/marketing/organic", tags=["marketing-organic"])


class NotBuilt(Problem):
    status = 501
    title = "Not built yet"


async def marketing_person(actor: CurrentActor) -> Actor:
    """Every endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("Organic and AEO is for the Marketing team.")
    return actor


Person = Annotated[Actor, Depends(marketing_person)]


@router.get("/ai-answers", response_model=AiAnswersOut)
async def ai_answers(session: DbSession, actor: Person) -> AiAnswersOut:
    return AiAnswersOut(banner=BannerOut(kind="info", text=refusals.NEVER_RAN))


@router.post("/ai-answers/run", response_model=RunAccepted, status_code=202)
async def run_ai_answers(session: DbSession, actor: MarketingAdmin) -> RunAccepted:
    raise NotBuilt("The monitor run is not built yet.")


@router.post("/gaps/{gap_id}/add-to-plan", response_model=SlotAdded)
async def gap_add_to_plan(gap_id: uuid.UUID, session: DbSession, actor: Person) -> SlotAdded:
    raise NotBuilt("Add to Plan is not built yet.")


@router.post("/gaps/{gap_id}/ignore", response_model=GapOut)
async def gap_ignore(gap_id: uuid.UUID, session: DbSession, actor: Person) -> GapOut:
    raise NotBuilt("Ignore is not built yet.")


@router.post("/gaps/{gap_id}/reopen", response_model=GapOut)
async def gap_reopen(gap_id: uuid.UUID, session: DbSession, actor: Person) -> GapOut:
    raise NotBuilt("Reopen is not built yet.")


@router.get("/site-audit", response_model=SiteAuditOut)
async def site_audit(session: DbSession, actor: Person) -> SiteAuditOut:
    return SiteAuditOut()


@router.post("/site-audit/run", response_model=RunAccepted, status_code=202)
async def run_site_audit(session: DbSession, actor: MarketingAdmin) -> RunAccepted:
    raise NotBuilt("The audit run is not built yet.")


@router.post("/findings/{finding_id}/fix", response_model=FindingOut)
async def finding_fix(finding_id: uuid.UUID, session: DbSession, actor: Person) -> FindingOut:
    raise NotBuilt("Fix it is not built yet.")


@router.post("/findings/{finding_id}/add-to-plan", response_model=PieceMade)
async def finding_add_to_plan(finding_id: uuid.UUID, session: DbSession, actor: Person) -> PieceMade:
    raise NotBuilt("Add to Plan is not built yet.")


@router.post("/findings/{finding_id}/ignore", response_model=FindingOut)
async def finding_ignore(finding_id: uuid.UUID, session: DbSession, actor: Person) -> FindingOut:
    raise NotBuilt("Ignore is not built yet.")


@router.post("/findings/{finding_id}/confirm-fixed", response_model=FindingOut)
async def finding_confirm_fixed(finding_id: uuid.UUID, session: DbSession, actor: Person) -> FindingOut:
    raise NotBuilt("Confirm fixed is not built yet.")


@router.post("/findings/{finding_id}/still-wrong", response_model=FindingOut)
async def finding_still_wrong(finding_id: uuid.UUID, session: DbSession, actor: Person) -> FindingOut:
    raise NotBuilt("It is still wrong is not built yet.")
