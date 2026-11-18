"""Where the tools' consent screens send the browser back. No sign-in of its own (Reddit's redirect cannot carry one): the one-time state vouches for it, as for the outreach inbox callback."""
from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import RedirectResponse

from gtm.modules.tool_sync import reddit_connect
from gtm.platform.db import DbSession

router = APIRouter(prefix="/oauth", tags=["tool oauth"])


@router.get("/reddit/callback", include_in_schema=False)
async def reddit_callback(session: DbSession, code: str | None = Query(None), state: str | None = Query(None), error: str | None = Query(None)) -> RedirectResponse:
    target = await reddit_connect.finish(session, code, state, error)
    await session.commit()
    return RedirectResponse(target, status_code=302)
