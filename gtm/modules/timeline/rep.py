"""A rep's own activity history: what they sent, called, touched on LinkedIn, met, noted and moved, newest first.

A rep reads only their own; an admin can read anyone's. Mail and meetings show only where the viewer may see them
(gtm.modules.mailboxes.privacy), so an admin reading a rep's history sees their private mail and calendar only where it's
clearly an account's, or the admin was on it.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import String, and_, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID

from gtm.modules.analytics import window
from gtm.modules.timeline.api import KindFilter, TimelinePage, _activities, _activities_query, _contacts, _deals, _meetings, _page
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

router = APIRouter(prefix="/timeline", tags=["timeline"])

_accounts = table("companies", column("id", UUID), column("name", String))


class RepOption(BaseModel):
    id: uuid.UUID
    name: str
    role: str | None
    active: bool


def _named(query, company_id):
    """Adds the account the row is on, to show and link from a history that spans accounts."""
    return query.add_columns(_accounts.c.id.label("account_id"), _accounts.c.name.label("account_name")).outerjoin(_accounts, _accounts.c.id == company_id)


@router.get("/reps", response_model=list[RepOption])
async def list_reps(session: DbSession, actor: CurrentActor) -> list[RepOption]:
    """Whose history an admin can open: everyone, current people first."""
    if not actor.is_admin:
        raise Forbidden("Only an admin can open another rep's history.")
    rows = (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.role, UserRecord.is_active)
                                  .order_by(UserRecord.is_active.desc(), UserRecord.name))).all()  # fmt: skip
    return [RepOption(id=row.id, name=row.name or "Unnamed", role=row.role, active=bool(row.is_active)) for row in rows]


@router.get("/reps/{user_id}", response_model=TimelinePage)
async def get_rep_timeline(
    user_id: uuid.UUID,
    session: DbSession,
    actor: CurrentActor,
    cursor: str | None = None,
    limit: int = Query(30, ge=1, le=100),
    kind: KindFilter = [],
    from_date: date | None = Query(None, alias="from", description="First day, in the workspace's timezone."),
    to_date: date | None = Query(None, alias="to", description="Last day, in the workspace's timezone."),
) -> TimelinePage:
    """Everything the rep did: activities they made (their own mailbox's mail too, which its sync files as theirs), Aircall
    calls nobody made in the CRM that Aircall puts them on, and meetings they own or brought in from their calendar."""
    if user_id != actor.user_id and not actor.is_admin:
        raise Forbidden("You can see only your own history.")
    rep = await session.get(UserRecord, user_id)
    if rep is None:
        raise NotFound("That person isn't in the CRM.")
    if from_date and to_date and to_date < from_date:
        raise Unprocessable("The period ends before it starts.")

    a, m = _activities, _meetings
    meetings_at = func.coalesce(m.c.scheduled_at, m.c.created_at)
    tz = window.zone(await window.analytics_settings(session))
    in_range_a, in_range_m = [], []
    if from_date:
        in_range_a.append(a.c.created_at >= window.midnight(from_date, tz))
        in_range_m.append(meetings_at >= window.midnight(from_date, tz))
    if to_date:
        in_range_a.append(a.c.created_at < window.midnight(to_date + timedelta(days=1), tz))
        in_range_m.append(meetings_at < window.midnight(to_date + timedelta(days=1), tz))

    on = func.coalesce(_deals.c.company_id, _contacts.c.company_id)
    branches = [_named(_activities_query(and_(a.c.created_by_id == user_id, *in_range_a)), on)]
    if (rep.name or "").strip():
        aircall = and_(a.c.created_by_id.is_(None), a.c.type == "call", func.lower(a.c.aircall_user_name) == rep.name.strip().lower(), *in_range_a)
        branches.append(_named(_activities_query(aircall), on))
    meets = _named(select(m, meetings_at.label("at")).where(or_(m.c.owner_user_id == user_id, m.c.synced_by_user_id == user_id), *in_range_m), m.c.company_id)
    return await _page(session, branches, meets, cursor, limit, kinds=kind, viewer=actor.user_id)
