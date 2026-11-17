"""POST /events/fit/lookup: what the CRM knows about these company domains. For Studio's fit research agent only: it proves itself with the Studio service token, like every
other Studio result; no user signs in. Read only."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Header, HTTPException, status

from gtm.modules.events import fit_lookup
from gtm.modules.sourcing import connection
from gtm.platform.db import DbSession

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/fit/lookup", response_model=fit_lookup.FitLookup, include_in_schema=False)
async def event_fit_lookup(
    body: fit_lookup.FitLookupBody, session: DbSession, authorization: str | None = Header(default=None)
) -> fit_lookup.FitLookup:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not await connection.token_ok(session, token):
        logger.warning("Fit lookup refused: not the current service token")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not the current Studio service token.")
    return await fit_lookup.lookup(session, body.domains)
