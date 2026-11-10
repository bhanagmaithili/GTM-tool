"""The context API under /api/v1, for agents rather than people: Studio calls it with the service token (spec section 27)."""
from typing import Any
from uuid import UUID

import hashlib

from fastapi import APIRouter, Body, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

from app.core.dependencies import DBSession
from gtm.modules.context import known_lookup, service
from gtm.modules.sourcing import connection
from gtm.platform.types import utc_now_naive


async def _require_service_token(session: DBSession, authorization: str | None = Header(default=None), x_beacon_service_token: str | None = Header(default=None)) -> None:
    """The token from Settings → Integrations → Agent Studio. With none made, nothing gets in."""
    scheme, _, bearer = (authorization or "").partition(" ")
    if not await connection.token_ok(session, x_beacon_service_token or (bearer if scheme.lower() == "bearer" else None)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "A service token is required.")


router = APIRouter(prefix="/context", tags=["context"], dependencies=[Depends(_require_service_token)])


def _found(built: dict[str, Any] | None) -> dict[str, Any]:
    if built is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That record doesn't exist.")
    return built


@router.get("/contact/{contact_id}")
async def contact_context(contact_id: UUID, session: DBSession) -> dict[str, Any]:
    return _found(await service.for_contact(session, contact_id, utc_now_naive()))


@router.get("/account/{company_id}")
async def account_context(company_id: UUID, session: DBSession) -> dict[str, Any]:
    return _found(await service.for_account(session, company_id, utc_now_naive()))


@router.get("/deal/{deal_id}")
async def deal_context(deal_id: UUID, session: DBSession) -> dict[str, Any]:
    return _found(await service.for_deal(session, deal_id, utc_now_naive()))


class Candidate(BaseModel):
    domain: str = Field("", max_length=300, description="A website or domain, as found.")
    name: str = Field("", max_length=300, description="The company's name, as found.")


class KnownCompaniesAsk(BaseModel):
    candidates: list[Candidate] = Field(description=f"Up to {known_lookup.MAX_CANDIDATES} companies, each with a domain, a name or both.")
    crm_run_id: str | None = Field(None, description="The run asking, so the run log counts the lookup. Optional.")


@router.post("/known-companies")
async def known_companies(
    session: DBSession, ask: KnownCompaniesAsk = Body(...), authorization: str | None = Header(default=None), x_beacon_service_token: str | None = Header(default=None)
) -> dict[str, Any]:
    """Which of these companies the CRM already knows, and why, before research is spent on them. Same rules as the skip list and the hand-back gate.

    ``known`` true means skip it. ``returning`` true means its holds have expired and research may look again.
    """
    if not ask.candidates or len(ask.candidates) > known_lookup.MAX_CANDIDATES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Send between 1 and {known_lookup.MAX_CANDIDATES} candidates a call.")
    scheme, _, bearer = (authorization or "").partition(" ")
    presented = (x_beacon_service_token or (bearer if scheme.lower() == "bearer" else "")).strip()
    wait = known_lookup.too_many(hashlib.sha256(presented.encode()).hexdigest())
    if wait is not None:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many lookups a minute. Try again shortly.", headers={"Retry-After": str(int(wait) + 1)})
    run_id = None
    if ask.crm_run_id:
        try:
            run_id = UUID(ask.crm_run_id)
        except ValueError:
            run_id = None
    now = utc_now_naive()
    return {"results": await known_lookup.lookup(session, now.date(), [(item.domain, item.name) for item in ask.candidates], run_id, now)}
