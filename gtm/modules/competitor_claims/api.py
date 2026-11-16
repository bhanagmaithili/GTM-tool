"""Competitor claims (Marketing): a statement about a competitor with its source, approved by the product reviewer or an admin. Nothing is sent from here."""
from __future__ import annotations

import uuid

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from sqlalchemy import select

from gtm.modules.competitor_claims import importer, service
from gtm.modules.competitor_claims.models import CompetitorClaimRecord as Record
from gtm.modules.competitor_claims.schemas import CompetitorClaim, CompetitorClaimChange, CompetitorClaimCreate, CompetitorClaimDetail, ClaimRetire, Status
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/competitor-claims", tags=["competitor-claims"])


@router.get("", response_model=list[CompetitorClaim])
async def list_competitor_claims(session: DbSession, actor: CurrentActor, competitor: str | None = None, status: Status | None = None) -> list[CompetitorClaim]:
    """Every recorded claim, newest change first. An approved claim past its end date reads 'expired'."""
    service.require_marketing(actor)
    query = select(Record).order_by(Record.updated_at.desc(), Record.id).limit(500)
    if competitor:
        exact = competitor.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")  # % and _ are letters here, not wildcards
        query = query.where(Record.competitor.ilike(exact, escape="\\"))
    if status:
        query = query.where(Record.status == status)
    return await service.items(session, actor, list((await session.scalars(query)).all()))


@router.get("/competitors", response_model=list[str])
async def list_competitors(session: DbSession, actor: CurrentActor) -> list[str]:
    """The competitors named so far, for the picker."""
    service.require_marketing(actor)
    return await service.competitors(session)


@router.post("/import/dry-run", response_model=importer.ClaimImportResult)
async def check_claims_import(session: DbSession, actor: CurrentActor, file: UploadFile = File(...)) -> importer.ClaimImportResult:
    """Check a CSV (ID, competitor, claim, source URL, date seen, expires): each row is shown as create, left alone (it exists) or refused, with why. Nothing is written."""
    service.require_marketing(actor)
    return await importer.check(session, actor, await file.read(importer.MAX_BYTES + 1))


@router.post("/import/apply", response_model=importer.ClaimImportResult, status_code=201)
async def apply_claims_import(session: DbSession, actor: CurrentActor, file: UploadFile = File(...), confirm_sha: Annotated[str, Form(description="The file_sha the check of this same file returned.")] = "") -> importer.ClaimImportResult:
    """Create the new claims from a CSV that was checked, as drafts for the product reviewer or an admin to approve. A claim that already exists is never changed; refused rows are listed, not dropped."""
    service.require_marketing(actor)
    return await importer.apply(session, actor, await file.read(importer.MAX_BYTES + 1), confirm_sha)


@router.post("", response_model=CompetitorClaimDetail, status_code=201)
async def create_competitor_claim(body: CompetitorClaimCreate, session: DbSession, actor: CurrentActor) -> CompetitorClaimDetail:
    """Record a claim as a draft: it can't be used until the product reviewer or an admin approves it. It ends six months after it was seen unless you say otherwise."""
    service.require_marketing(actor)
    now = utc_now_naive()
    seen = body.seen_on or service.today()
    claim = Record(
        id=uuid.uuid4(), competitor=body.competitor.strip(), claim=body.claim.strip(), source_url=service.tidy(body.source_url), evidence=service.tidy(body.evidence), seen_on=seen,
        expires_on=body.expires_on or service.six_months_after(seen), status="draft", created_by_id=actor.user_id, created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(claim)
    await session.flush()
    service.log(session, claim, actor, "created", f"{claim.competitor}: {claim.claim[:100]}")
    await session.commit()
    return await service.detail(session, actor, claim)


@router.get("/{claim_id}", response_model=CompetitorClaimDetail)
async def get_competitor_claim(claim_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> CompetitorClaimDetail:
    service.require_marketing(actor)
    return await service.detail(session, actor, await service.get(session, claim_id))


@router.patch("/{claim_id}", response_model=CompetitorClaimDetail)
async def change_competitor_claim(claim_id: uuid.UUID, body: CompetitorClaimChange, session: DbSession, actor: CurrentActor) -> CompetitorClaimDetail:
    """Change a claim. Every change is logged with what it was and what it became. Changing what an approved claim says sends it back to draft for a new approval."""
    service.require_marketing(actor)
    claim = await service.get(session, claim_id)
    service.need_open(claim)
    sent = body.model_dump(exclude_unset=True)
    old = {f: getattr(claim, f) for f in service.FIELDS}
    new = {f: (service.tidy(sent[f]) if isinstance(sent.get(f), str) else sent[f]) if f in sent else old[f] for f in service.FIELDS}
    for must in ("competitor", "claim", "seen_on"):
        new[must] = new[must] or old[must]  # these can be changed but never emptied
    if new["expires_on"] is None:
        new["expires_on"] = service.six_months_after(new["seen_on"])  # null puts the end date back to its default
    if new["expires_on"] < new["seen_on"]:
        raise Unprocessable("The end date can't be before the day it was seen.")
    changed = service.describe(old, new)
    if changed:
        reopen = claim.status == "approved" and any(old[f] != new[f] for f in service.CONTENT)
        for f, v in new.items():
            setattr(claim, f, v)
        service.log(session, claim, actor, "changed", changed)
        if reopen:
            claim.status, claim.approved_by_id, claim.approved_at = "draft", None, None
            service.log(session, claim, actor, "reopened", "What it says changed, so it needs a new approval.")
        await session.commit()
    return await service.detail(session, actor, claim)


@router.post("/{claim_id}/approve", response_model=CompetitorClaimDetail)
async def approve_competitor_claim(claim_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> CompetitorClaimDetail:
    """Approve a draft claim: the product reviewer or an admin (never its author unless an admin). It needs its source and a live end date."""
    service.require_marketing(actor)
    claim = await service.get(session, claim_id)
    service.check_approvable(claim, actor, await service.product_holder(session))
    claim.status, claim.approved_by_id, claim.approved_at = "approved", actor.user_id, utc_now_naive()
    service.log(session, claim, actor, "approved", None)
    await session.commit()
    return await service.detail(session, actor, claim)


@router.post("/{claim_id}/retire", response_model=CompetitorClaimDetail)
async def retire_competitor_claim(claim_id: uuid.UUID, body: ClaimRetire, session: DbSession, actor: CurrentActor) -> CompetitorClaimDetail:
    """Take a claim out of use for good (nothing is deleted). A new claim replaces it."""
    service.require_marketing(actor)
    claim = await service.get(session, claim_id)
    service.need_open(claim)
    claim.status = "retired"
    service.log(session, claim, actor, "retired", service.tidy(body.reason))
    await session.commit()
    return await service.detail(session, actor, claim)
