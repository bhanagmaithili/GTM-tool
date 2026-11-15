"""A rep's own activity history: what they sent, called, touched on LinkedIn, met, noted and moved, newest first.

A rep reads only their own; an admin can read anyone's. Mail and meetings show only where the viewer may see them
(gtm.modules.mailboxes.privacy), so an admin reading a rep's history sees their private mail and calendar only where it's
clearly an account's, or the admin was on it.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta, timezone

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import String, and_, cast, column, func, or_, select, table, tuple_
from sqlalchemy.dialects.postgresql import UUID

from gtm.modules.accounts.partner_only import in_this_workspace
from gtm.modules.analytics import window
from gtm.modules.timeline.api import KindFilter, TimelinePage, _activities, _activities_query, _contacts, _decode, _deals, _meetings, _only, _page
from gtm.platform import workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/timeline", tags=["timeline"])

_accounts = table("companies", column("id", UUID), column("name", String))
# A search finds its words first and only then checks who may see each match, so the privacy check runs on the matches, not
# on a rep's whole history (Data's EXPLAIN on 5 Nov: 6.5 s on Bhavya's 2,205 activities to find 2). Up to this many matches
# a page; a page whose matches the viewer may not see past this ends there.
SEARCH_MATCHES = 500
MIN_SEARCH = 2


class RepOption(BaseModel):
    id: uuid.UUID
    name: str
    role: str | None
    active: bool


def _like(text: str):
    """A case-blind contains-match for what someone typed, their % and _ taken literally."""
    escaped = text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return lambda col: func.coalesce(col, "").ilike(f"%{escaped}%", escape="\\")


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
    last_days: int | None = Query(None, ge=1, le=366, description="Today and the days before it, this many in all (1 is today), in the workspace's timezone; instead of from."),
    q: str | None = Query(None, max_length=200, description="Words in the person's name or email, the account, a subject, or the text."),
    account_id: uuid.UUID | None = Query(None, description="Only what was on this account."),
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
    # History is what happened: nothing dated after now, so a recurring meeting's next instances stay off it.
    now = utc_now_naive()
    if last_days and not from_date:
        from_date = now.replace(tzinfo=timezone.utc).astimezone(tz).date() - timedelta(days=last_days - 1)
    only_a, only_m = [a.c.created_at <= now], [meetings_at <= now]
    if from_date:
        only_a.append(a.c.created_at >= window.midnight(from_date, tz))
        only_m.append(meetings_at >= window.midnight(from_date, tz))
    if to_date:
        only_a.append(a.c.created_at < window.midnight(to_date + timedelta(days=1), tz))
        only_m.append(meetings_at < window.midnight(to_date + timedelta(days=1), tz))

    on = func.coalesce(_deals.c.company_id, _contacts.c.company_id)
    # What the workspace's own accounts and meetings saw: Sales never lists a partner-only account's work, nor Partnerships a Sales one's (A7, 14 Nov).
    only_a.append(in_this_workspace(on, nullable=True))
    only_m += [in_this_workspace(m.c.company_id, nullable=True), workspace.mine(m.c.workspace)]
    if account_id:
        only_a.append(on == account_id)
        only_m.append(m.c.company_id == account_id)
    searching = bool(q and len(q.strip()) >= MIN_SEARCH)
    if searching:
        like = _like(q)
        person = func.concat_ws(" ", _contacts.c.first_name, _contacts.c.last_name)
        only_a.append(or_(*(like(col) for col in (a.c.email_subject, a.c.content, a.c.email_from, a.c.email_to, person, _contacts.c.email, _accounts.c.name))))
        only_m.append(or_(like(m.c.title), like(cast(m.c.attendees, String)), like(_accounts.c.name)))
    mine = [a.c.created_by_id == user_id]
    if (rep.name or "").strip():
        mine.append(and_(a.c.created_by_id.is_(None), a.c.type == "call", func.lower(a.c.aircall_user_name) == rep.name.strip().lower()))
    if searching:
        found = select(a.c.id).select_from(
            a.outerjoin(_contacts, _contacts.c.id == a.c.contact_id).outerjoin(_deals, _deals.c.id == a.c.deal_id).outerjoin(_accounts, _accounts.c.id == on)
        ).where(or_(*mine), *only_a)  # fmt: skip
        if cursor:
            at, key = _decode(cursor)
            found = found.where(tuple_(a.c.created_at, func.cast(a.c.id, String)) < (at, key))
        found = _only(found, kind).order_by(a.c.created_at.desc(), a.c.id.desc()).limit(SEARCH_MATCHES)
        branches = [_named(_activities_query(a.c.id.in_((await session.scalars(found)).all())), on)]
    else:
        branches = [_named(_activities_query(and_(rule, *only_a)), on) for rule in mine]
    meets = _named(select(m, meetings_at.label("at")).where(or_(m.c.owner_user_id == user_id, m.c.synced_by_user_id == user_id), *only_m), m.c.company_id)
    return await _page(session, branches, meets, cursor, limit, kinds=kind, viewer=actor.user_id)
