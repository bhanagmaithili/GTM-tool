"""Organic and AEO: /marketing/organic. The AI answers screen and the Site audit screen read and act through here. Reads: the Marketing workspace. Running an audit (it can cost Studio spend): marketing admins, like the Control panel. Nothing is sent, posted or published."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from gtm.modules.marketing_organic import reads_ai, reads_site, run_gate, writes_gap, writes_site
from gtm.modules.marketing_organic.schemas import AiAnswersOut, FindingOut, GapOut, PieceMade, RunAccepted, SiteAuditOut, SlotAdded
from gtm.modules.marketing_plan import audits_run
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Forbidden

router = APIRouter(prefix="/marketing/organic", tags=["marketing-organic"])



async def marketing_person(actor: CurrentActor) -> Actor:
    """Every endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("Organic and AEO is for the Marketing team.")
    return actor


Person = Annotated[Actor, Depends(marketing_person)]


@router.get("/ai-answers", response_model=AiAnswersOut)
async def ai_answers(session: DbSession, actor: Person) -> AiAnswersOut:
    return await reads_ai.read(session)


async def _run(session: DbSession, actor: Actor, kind: run_gate.Kind) -> RunAccepted:
    """Run now: the shared gate first (exact words, 409), then the existing audit start with its own switches. Nothing is started when the gate says no."""
    why = await run_gate.refusal(session, kind)
    if why:
        raise Conflict(why)
    run = await audits_run.run_now(session, run_gate.KEYS[kind], actor.user_id)  # hand C's Run now: its own refusals are 409 in the exact words
    await session.commit()
    return RunAccepted(run_id=run.id)


@router.post("/ai-answers/run", response_model=RunAccepted, status_code=202)
async def run_ai_answers(session: DbSession, actor: MarketingAdmin) -> RunAccepted:
    return await _run(session, actor, "ai")


@router.post("/gaps/{gap_id}/add-to-plan", response_model=SlotAdded)
async def gap_add_to_plan(gap_id: uuid.UUID, session: DbSession, actor: Person) -> SlotAdded:
    return await writes_gap.add_to_plan(session, await writes_gap.gap_of(session, gap_id))


@router.post("/gaps/{gap_id}/ignore", response_model=GapOut)
async def gap_ignore(gap_id: uuid.UUID, session: DbSession, actor: Person) -> GapOut:
    return await writes_gap.ignore(session, await writes_gap.gap_of(session, gap_id), actor.user_id)


@router.post("/gaps/{gap_id}/reopen", response_model=GapOut)
async def gap_reopen(gap_id: uuid.UUID, session: DbSession, actor: Person) -> GapOut:
    return await writes_gap.reopen(session, await writes_gap.gap_of(session, gap_id))


@router.get("/site-audit", response_model=SiteAuditOut)
async def site_audit(session: DbSession, actor: Person) -> SiteAuditOut:
    return await reads_site.read(session)


@router.post("/site-audit/run", response_model=RunAccepted, status_code=202)
async def run_site_audit(session: DbSession, actor: MarketingAdmin) -> RunAccepted:
    return await _run(session, actor, "site")


@router.post("/findings/{finding_id}/fix", response_model=FindingOut)
async def finding_fix(finding_id: uuid.UUID, session: DbSession, actor: Person) -> FindingOut:
    return await writes_site.fix(session, await writes_site.finding_of(session, finding_id), actor.user_id)


@router.post("/findings/{finding_id}/add-to-plan", response_model=PieceMade)
async def finding_add_to_plan(finding_id: uuid.UUID, session: DbSession, actor: Person) -> PieceMade:
    return await writes_site.add_to_plan(session, await writes_site.finding_of(session, finding_id), actor.user_id)


@router.post("/findings/{finding_id}/ignore", response_model=FindingOut)
async def finding_ignore(finding_id: uuid.UUID, session: DbSession, actor: Person) -> FindingOut:
    return await writes_site.ignore(session, await writes_site.finding_of(session, finding_id), actor.user_id)


@router.post("/findings/{finding_id}/confirm-fixed", response_model=FindingOut)
async def finding_confirm_fixed(finding_id: uuid.UUID, session: DbSession, actor: Person) -> FindingOut:
    return await writes_site.confirm_fixed(session, await writes_site.finding_of(session, finding_id))


@router.post("/findings/{finding_id}/still-wrong", response_model=FindingOut)
async def finding_still_wrong(finding_id: uuid.UUID, session: DbSession, actor: Person) -> FindingOut:
    return await writes_site.still_wrong(session, await writes_site.finding_of(session, finding_id))
