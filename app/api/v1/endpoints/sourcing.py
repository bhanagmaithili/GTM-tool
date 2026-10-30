"""The two sourcing routes the spec names under /api/v1. The work lives in the rebuilt app (gtm.modules.sourcing)."""
from typing import Any, Literal

from fastapi import APIRouter, Body, Header, HTTPException, status

from app.core.dependencies import CurrentUser, DBSession
from gtm.modules.sourcing import events, known
from gtm.modules.sourcing.vocabulary import REVIEW_CAPABILITY
from gtm.platform.identity import capabilities_for
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["sourcing"])


@router.get("/sourcing/known-domains")
async def known_domains(section: Literal["sales", "partner"], session: DBSession, user: CurrentUser) -> list[dict[str, Any]]:
    """What research is told to skip (spec 5.2)."""
    if REVIEW_CAPABILITY[section] not in await capabilities_for(session, user.role, user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This sourcing section isn't part of your role.")
    return known.entries_for_api(await known.build(session, utc_now_naive().date()))


@router.post("/studio/events")
async def studio_events(session: DBSession, body: dict[str, Any] = Body(...), x_studio_secret: str | None = Header(default=None)) -> dict[str, Any]:
    """Results from Agent Studio (spec 8.6). No user signs in here: Studio proves itself with a shared secret."""
    if not events.authorized(x_studio_secret):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Studio's secret is missing or wrong.")
    return await events.handle(session, body)
