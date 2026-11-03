"""Where Agent Studio posts what its workflows and agents found (spec 29.2). No user signs in here: Studio proves itself with the service token."""
import logging
from typing import Any

from fastapi import APIRouter, Body, Header, HTTPException, status

from app.core.dependencies import DBSession
from gtm.modules.linkedin_watch import classify
from gtm.modules.sourcing import connection, results
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/studio", tags=["studio"])


async def _require_token(session: DBSession, authorization: str | None, doing: str) -> None:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not await connection.token_ok(session, token):
        # Never the token itself. Its length is enough to tell a wrong token from something that was never a token.
        logger.warning("Studio %s refused: %s", doing, f"a {len(token)}-character token that isn't the current one" if scheme.lower() == "bearer" else "no bearer token")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "A service token is required.")


@router.post("/ping")
async def ping_studio_connection(session: DBSession, authorization: str | None = Header(default=None)) -> dict[str, bool]:
    """For the connector's auth test: a 200 means this is the current token. It changes nothing."""
    await _require_token(session, authorization, "ping")
    return {"ok": True}


@router.post("/results")
async def post_studio_result(session: DBSession, body: dict[str, Any] = Body(...), authorization: str | None = Header(default=None)) -> dict[str, Any]:
    await _require_token(session, authorization, "result")
    return await results.receive(session, body, utc_now_naive())


@router.post("/post-results")
async def post_studio_post_results(session: DBSession, body: dict[str, Any] = Body(...), authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """The Intent Tracking Agent's answer for a batch of LinkedIn posts (spec 47.2)."""
    await _require_token(session, authorization, "post result")
    return await classify.take(session, body, utc_now_naive())
