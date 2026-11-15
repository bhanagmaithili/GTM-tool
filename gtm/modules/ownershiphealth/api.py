"""The Ownership health list: accounts missing an owner, AE or SDR, and deals whose owner differs from their account's. Read-only; for the Head of Sales and admins."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from gtm.modules.dealcycle import store
from gtm.modules.ownershiphealth import query
from gtm.modules.ownershiphealth.schemas import OwnershipHealth
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/ownership-health", tags=["ownership-health"])


async def viewer(actor: CurrentActor) -> Actor:
    if not actor.is_admin:
        raise Forbidden("Ownership health is for the Head of Sales and admins.")
    return actor


Viewer = Annotated[Actor, Depends(viewer)]


@router.get("", response_model=OwnershipHealth)
async def get_ownership_health(session: DbSession, actor: Viewer) -> OwnershipHealth:
    """Every account that needs an owner, an AE or an SDR, and every open deal whose owner or SDR differs from its account's, as of now. Nothing is stored: fix it and the row is gone."""
    found = await query.build(session)
    found.switch_on = bool((await store.settings_of(session)).ownership_flag_on)
    return found
