"""An event's spend lines: /events/{event_id}/spend-lines. Anyone signed in (but a Finance account: gtm.platform.finance_access) can read; the people who edit events can change. Sends nothing."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.events import spend_lines as service
from gtm.modules.events.spend_lines_schemas import SpendLineChange, SpendLineCreate, SpendLines
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/{event_id}/spend-lines")


def _may_edit(actor: Actor) -> bool:
    return actor.can("manage_events") or actor.can("manage_sourcing")  # the same people as the event's own edits


def _require_edit(actor: Actor) -> None:
    if not _may_edit(actor):
        raise Forbidden("Working on events isn't part of your role.")


@router.get("", response_model=SpendLines)
async def list_event_spend_lines(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SpendLines:
    """The event's lines, a total per currency (never converted or added across currencies), and its approval requests a line can point at."""
    return await service.read(session, event_id, _may_edit(actor))


@router.post("", response_model=SpendLines, status_code=status.HTTP_201_CREATED)
async def add_event_spend_line(event_id: uuid.UUID, body: SpendLineCreate, session: DbSession, actor: CurrentActor) -> SpendLines:
    _require_edit(actor)
    await service.add(session, event_id, body, actor.user_id, utc_now_naive())
    await session.commit()
    return await service.read(session, event_id, True)


@router.patch("/{line_id}", response_model=SpendLines)
async def change_event_spend_line(event_id: uuid.UUID, line_id: uuid.UUID, body: SpendLineChange, session: DbSession, actor: CurrentActor) -> SpendLines:
    _require_edit(actor)
    await service.change(session, event_id, line_id, body, actor.user_id, utc_now_naive())
    await session.commit()
    return await service.read(session, event_id, True)


@router.delete("/{line_id}", response_model=SpendLines)
async def remove_event_spend_line(event_id: uuid.UUID, line_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SpendLines:
    _require_edit(actor)
    await service.remove(session, event_id, line_id, actor.user_id, utc_now_naive())
    await session.commit()
    return await service.read(session, event_id, True)
