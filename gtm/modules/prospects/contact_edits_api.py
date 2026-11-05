"""Admins' one view of recent phone, email and LinkedIn changes on prospects (Rakesh, 5 Nov)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from gtm.modules.prospects import contact_edits
from gtm.modules.prospects.contact_edits import ContactEdit
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/prospects", tags=["prospects"])


@router.get("/contact-edits", response_model=list[ContactEdit])
async def list_contact_edits(session: DbSession, actor: CurrentActor, days: Annotated[int, Query(ge=1, le=365)] = 30) -> list[ContactEdit]:
    """Who changed which prospect's phone, email or LinkedIn, from what to what, newest first. Admins only."""
    return await contact_edits.listing(session, actor, days=days)
