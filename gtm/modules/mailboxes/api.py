"""Connected mailboxes: mine, the team's (admins and the sales head), and the never-log list."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from gtm.modules.mailboxes import service
from gtm.modules.mailboxes.schemas import MyMailboxes, NeverLogCreate, NeverLogEntry, NeverLogList, TeamMailboxes
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/mailboxes", tags=["mailboxes"])


@router.get("/me", response_model=MyMailboxes)
async def get_my_mailboxes(session: DbSession, actor: CurrentActor) -> MyMailboxes:
    """Every mailbox I've connected and how each is syncing."""
    return await service.mine(session, actor)


@router.get("/team", response_model=TeamMailboxes)
async def get_team_mailboxes(session: DbSession, actor: CurrentActor) -> TeamMailboxes:
    """Every active teammate's mailboxes: who hasn't connected, whose need attention, and the rest."""
    return await service.team(session, actor)


@router.get("/never-log", response_model=NeverLogList)
async def get_never_log(session: DbSession, actor: CurrentActor) -> NeverLogList:
    """The addresses and domains no mailbox logs, and the ones only my mailbox skips."""
    return await service.never_log(session, actor)


@router.post("/never-log", response_model=NeverLogEntry, status_code=201)
async def add_never_log_entry(body: NeverLogCreate, session: DbSession, actor: CurrentActor) -> NeverLogEntry:
    """Stop logging email with an address or domain: for everyone (admins and the sales head) or just my mailbox."""
    return await service.add_never_log(session, actor, body)


@router.delete("/never-log/{entry_id}", status_code=204)
async def remove_never_log_entry(entry_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    """Log email with that address or domain again (from now on; nothing skipped before comes back)."""
    await service.remove_never_log(session, actor, entry_id)
    return Response(status_code=204)
