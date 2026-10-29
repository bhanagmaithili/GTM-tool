"""Reads for the Chrome extension. Its writes (log a touch, add a prospect or an account, save a signal) go through
the same endpoints the CRM uses, marked as made from the extension."""
from __future__ import annotations

from fastapi import APIRouter, Query

from gtm.modules.extension import service
from gtm.modules.extension.schemas import CompanyLookup, PersonLookup
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/extension", tags=["extension"])


@router.get("/person", response_model=PersonLookup)
async def lookup_person(
    session: DbSession,
    _actor: CurrentActor,
    linkedin: str | None = Query(None, max_length=500, description="The LinkedIn profile address the rep is on."),
    name: str | None = Query(None, max_length=200, description="The name on the profile, for prospects saved without it."),
    company: str | None = Query(None, max_length=200, description="Their current company, as the profile names it."),
    domain: str | None = Query(None, max_length=300, description="That company's website, when the page shows it."),
) -> PersonLookup:
    """Who this LinkedIn profile is in the CRM: the prospect, their account and who works it."""
    return await service.person(session, linkedin=linkedin, name=name, company_name=company, domain=domain)


@router.get("/company", response_model=CompanyLookup)
async def lookup_company(
    session: DbSession,
    _actor: CurrentActor,
    domain: str | None = Query(None, max_length=300, description="The website the rep is on, or its address."),
    name: str | None = Query(None, max_length=200, description="The company's name, from a LinkedIn company page."),
) -> CompanyLookup:
    """The account a website or a company page is about, with its deal and who works it."""
    return await service.company(session, domain=domain, name=name)
