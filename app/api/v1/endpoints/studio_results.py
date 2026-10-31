"""Where Agent Studio posts what its workflows and agents found (spec 29.2). No user signs in here: Studio proves itself with the service token."""
from typing import Any

from fastapi import APIRouter, Body, Header, HTTPException, status

from app.core.dependencies import DBSession
from gtm.modules.sourcing import connection, results
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/studio", tags=["studio"])


@router.post("/results")
async def post_studio_result(session: DBSession, body: dict[str, Any] = Body(...), authorization: str | None = Header(default=None)) -> dict[str, Any]:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not await connection.token_ok(session, token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "A service token is required.")
    return await results.receive(session, body, utc_now_naive())
