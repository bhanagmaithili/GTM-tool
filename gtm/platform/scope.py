"""Who is in-team, and what everyone else (the agency) may reach.

The agency, Beacon's outside prospecting partners, isn't in-team (owner decision, 2026-10-27). It works its book:
the accounts and prospects assigned to it as AE or SDR, the prospects on those accounts, and the meetings on them
or on its calendar. It never sees deals, the sales plan, analytics, reports, marketing, the lead inbox or Zippy.
A blank or unknown role is treated the same way. Inside the team every record stays open (see ``identity``).

``team_only`` guards whole areas; ``within_book`` checks every account, prospect, meeting, task or recording a
request names. Lists narrow themselves with ``book_of``.
"""
from __future__ import annotations

import uuid
from fastapi import Depends, Request
from sqlalchemy import ColumnElement, String, column, exists, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import TEAM_ROLES

TEAM_ONLY = "That's for the Beacon team. The agency works on the accounts and prospects assigned to it."
OUTSIDE = "That isn't one of the accounts or prospects assigned to you."

COMPANIES = table("companies", column("id", UUID), column("assigned_to_id", UUID), column("sdr_id", UUID))
CONTACTS = table("contacts", column("id", UUID), column("company_id", UUID), column("assigned_to_id", UUID), column("sdr_id", UUID))
MEETINGS = table("meetings", column("id", UUID), column("company_id", UUID), column("owner_user_id", UUID), column("synced_by_user_id", UUID))
TASKS = table("tasks", column("id", UUID), column("entity_type", String), column("entity_id", UUID), column("assigned_to_id", UUID), column("created_by_id", UUID))
RECORDINGS = table("call_recordings", column("id", UUID), column("contact_id", UUID), column("created_by_id", UUID))


def in_team(actor: Actor) -> bool:
    return actor.is_admin or actor.role in TEAM_ROLES


def book_of(actor: Actor) -> uuid.UUID | None:
    """Whose assigned records bound what someone sees: nobody's for the team, their own for anyone else."""
    return None if in_team(actor) else actor.user_id


def owns_account(user_id: uuid.UUID, account_id) -> ColumnElement[bool]:
    c = COMPANIES
    return exists().where(c.c.id == account_id, or_(c.c.assigned_to_id == user_id, c.c.sdr_id == user_id))


def owns_prospect(user_id: uuid.UUID, prospect_id) -> ColumnElement[bool]:
    """Assigned to them, or on an account that is."""
    p = CONTACTS
    return exists().where(p.c.id == prospect_id, or_(p.c.assigned_to_id == user_id, p.c.sdr_id == user_id, owns_account(user_id, p.c.company_id)))


def _meeting(user_id: uuid.UUID, meeting_id) -> ColumnElement[bool]:
    m = MEETINGS
    return exists().where(m.c.id == meeting_id, or_(m.c.owner_user_id == user_id, m.c.synced_by_user_id == user_id, owns_account(user_id, m.c.company_id)))


def _task(user_id: uuid.UUID, task_id) -> ColumnElement[bool]:
    t = TASKS
    record = or_(
        (t.c.entity_type == "company") & owns_account(user_id, t.c.entity_id),
        (t.c.entity_type == "contact") & owns_prospect(user_id, t.c.entity_id),
    )
    return exists().where(t.c.id == task_id, or_(t.c.assigned_to_id == user_id, t.c.created_by_id == user_id, record))


def _recording(user_id: uuid.UUID, recording_id) -> ColumnElement[bool]:
    r = RECORDINGS
    return exists().where(r.c.id == recording_id, or_(r.c.created_by_id == user_id, owns_prospect(user_id, r.c.contact_id)))


# The ids a request can name, and how each is checked. Deals and leads are the team's alone.
CHECKS = {
    "account_id": owns_account, "company_id": owns_account, "prospect_id": owns_prospect, "contact_id": owns_prospect,
    "meeting_id": _meeting, "task_id": _task, "recording_id": _recording,
}  # fmt: skip
TEAM_IDS = ("deal_id", "lead_id")
ENTITY_CHECKS = {"company": owns_account, "contact": owns_prospect}


def _as_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


async def outside_book(session: AsyncSession, user_id: uuid.UUID, named: dict[str, list[str]]) -> str | None:
    """Why a request reaches past someone's book (a message), or None when everything it names is theirs."""
    if any(named.get(key) for key in TEAM_IDS) or "team" in named.get("scope", ()) or "deal" in named.get("entity_type", ()):
        return TEAM_ONLY
    checks = [(CHECKS[key], value) for key in CHECKS for value in named.get(key, ())]
    for entity_type, entity_id in zip(named.get("entity_type", ()), named.get("entity_id", ())):
        if entity_type in ENTITY_CHECKS:
            checks.append((ENTITY_CHECKS[entity_type], entity_id))
    for check, value in checks:
        record_id = _as_uuid(value)
        if record_id is not None and not await session.scalar(select(check(user_id, record_id))):
            return OUTSIDE
    return None


async def team_only(actor: CurrentActor) -> None:
    if not in_team(actor):
        raise Forbidden(TEAM_ONLY)


async def within_book(request: Request, actor: CurrentActor, session: DbSession) -> None:
    """The team passes; anyone else only reaches the records in their book."""
    if in_team(actor):
        return
    named = {key: request.query_params.getlist(key) for key in request.query_params}
    named.update({key: [str(value)] for key, value in request.path_params.items()})
    if (why := await outside_book(session, actor.user_id, named)) is not None:
        raise Forbidden(why) if why == TEAM_ONLY else NotFound(why)


TeamOnly = Depends(team_only)
WithinBook = Depends(within_book)
