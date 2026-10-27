"""How the team is working an account: who's in the buying committee, who on our side knows them, and how warm it is.

Touches are calls, emails, LinkedIn touches and meetings logged on the account's
prospects or deals. The teammate closest to the account is the one with the
most recent and frequent touches (recent ones weigh more), the way Attio's
"strongest connection" reads a team's communication history.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import String, case, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.schemas import AccountEngagement, ChannelCount, CommitteeMember, CommitteeRole, LastTouch, NextMeeting, Relationship
from gtm.modules.meetings.levels import seniority
from gtm.modules.prospects.vocabulary import ENTITY as PROSPECT
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.picklists import options
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_contacts = table(
    "contacts", column("id", UUID), column("company_id", UUID), column("first_name", String), column("last_name", String),
    column("title", String), column("persona", String), column("sequence_status", String),
)  # fmt: skip
_deals = table("deals", column("id", UUID), column("company_id", UUID), column("deleted_at"))
_activities = table("activities", column("id", UUID), column("type", String), column("contact_id", UUID), column("deal_id", UUID), column("created_by_id", UUID), column("created_at"))
_meetings = table("meetings", column("id", UUID), column("company_id", UUID), column("title", String), column("scheduled_at"), column("status", String), column("is_internal"))

TOUCHES = ("call", "email", "linkedin", "meeting", "whatsapp")
NOT_HELD = ("cancelled", "no_show", "rescheduled")
RECENT, WINDOW, MONTH = timedelta(days=14), timedelta(days=90), timedelta(days=30)
UNKNOWN = "unknown"


def _on_account(account_id: uuid.UUID):
    """Touches on the account's prospects or its live deals."""
    a = _activities
    people = select(_contacts.c.id).where(_contacts.c.company_id == account_id)
    deals = select(_deals.c.id).where(_deals.c.company_id == account_id, _deals.c.deleted_at.is_(None))
    return a.c.type.in_(TOUCHES), or_(a.c.contact_id.in_(people), a.c.deal_id.in_(deals))


def last_touch_subquery(account_column):
    """The latest touch on an account, for the list's column, filter and "work next" sort.

    Two lookups (through its prospects, through its deals) rather than one OR,
    so each runs on its index for every account in the list.
    """
    a, c, d = _activities, _contacts, _deals
    by_people = (
        select(func.max(a.c.created_at)).select_from(a.join(c, c.c.id == a.c.contact_id))
        .where(c.c.company_id == account_column, a.c.type.in_(TOUCHES)).correlate_except(a, c).scalar_subquery()
    )  # fmt: skip
    by_deals = (
        select(func.max(a.c.created_at)).select_from(a.join(d, d.c.id == a.c.deal_id))
        .where(d.c.company_id == account_column, d.c.deleted_at.is_(None), a.c.type.in_(TOUCHES)).correlate_except(a, d).scalar_subquery()
    )  # fmt: skip
    return func.greatest(by_people, by_deals)


async def _committee(session: AsyncSession, account_id: uuid.UUID, per_person: dict) -> tuple[list[CommitteeRole], int]:
    """The account's prospects under their buying roles (the workspace's persona picklist), most worked first."""
    roles = {p.value: CommitteeRole(persona=p.value, label=p.label, hint=p.hint, people=[]) for p in await options(session, PROSPECT, "persona")}
    roles.setdefault(UNKNOWN, CommitteeRole(persona=UNKNOWN, label="Unknown", hint=None, people=[]))
    people = (await session.execute(select(_contacts).where(_contacts.c.company_id == account_id))).all()
    for person in people:
        touches, last_at = per_person.get(person.id, (0, None))
        roles.get(person.persona or UNKNOWN, roles[UNKNOWN]).people.append(
            CommitteeMember(
                id=person.id, name=" ".join(p for p in (person.first_name, person.last_name) if p) or "Unnamed prospect", title=person.title,
                seniority=seniority(person.title), touches=touches, last_touch_at=last_at, sequence_status=person.sequence_status,
            )  # fmt: skip
        )
    for role in roles.values():
        role.people.sort(key=lambda member: (-member.touches, member.name))
    return list(roles.values()), len(people)


async def account_engagement(session: AsyncSession, account_id: uuid.UUID) -> AccountEngagement:
    if not await session.scalar(select(AccountRecord.id).where(AccountRecord.id == account_id, AccountRecord.deleted_at.is_(None))):
        raise NotFound("This account doesn't exist or was deleted.")
    now = utc_now_naive()
    a = _activities
    on_account = _on_account(account_id)
    grouped = select(a.c.contact_id, func.count().label("touches"), func.max(a.c.created_at).label("last_at")).where(*on_account).group_by(a.c.contact_id)
    per_person = {row.contact_id: (row.touches, row.last_at) for row in (await session.execute(grouped)).all()}
    committee, prospects = await _committee(session, account_id, per_person)

    last = (await session.execute(select(a.c.type, a.c.created_at, a.c.created_by_id).where(*on_account).order_by(a.c.created_at.desc()).limit(1))).first()
    channels = (await session.execute(select(a.c.type, func.count()).where(*on_account, a.c.created_at >= now - MONTH).group_by(a.c.type))).all()
    weight = func.sum(case((a.c.created_at >= now - RECENT, 3), (a.c.created_at >= now - timedelta(days=45), 2), else_=1)).label("weight")
    closest = (
        await session.execute(
            select(a.c.created_by_id, func.count().label("touches"), func.max(a.c.created_at).label("last_at"), weight)
            .where(*on_account, a.c.created_by_id.is_not(None), a.c.created_at >= now - WINDOW)
            .group_by(a.c.created_by_id)
            .order_by(weight.desc())
            .limit(3)
        )
    ).all()
    ids = {row.created_by_id for row in closest} | ({last.created_by_id} if last and last.created_by_id else set())
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(list(ids))))).all()) if ids else {}

    def teammate(user_id: uuid.UUID | None) -> PersonRef | None:
        return PersonRef(id=user_id, name=names.get(user_id) or "Former teammate") if user_id else None

    m = _meetings
    client = (m.c.company_id == account_id, m.c.is_internal.is_not(True))
    upcoming = (
        await session.execute(
            select(m.c.id, m.c.title, m.c.scheduled_at)
            .where(*client, m.c.scheduled_at >= now, func.coalesce(m.c.status, "scheduled") == "scheduled")
            .order_by(m.c.scheduled_at)
            .limit(1)
        )
    ).first()
    held = await session.scalar(
        select(func.count()).select_from(m).where(*client, m.c.scheduled_at >= now - WINDOW, m.c.scheduled_at < now, func.coalesce(m.c.status, "scheduled").not_in(NOT_HELD))
    )
    return AccountEngagement(
        committee=committee,
        missing_roles=[role.persona for role in committee if role.persona != UNKNOWN and not role.people],
        prospects=prospects,
        untouched=sum(1 for role in committee for member in role.people if not member.touches),
        last_touch=LastTouch(at=last.created_at, channel=last.type, by=teammate(last.created_by_id)) if last else None,
        touches_30d=[ChannelCount(channel=channel, count=count) for channel, count in sorted(channels, key=lambda row: (-row[1], row[0]))],
        relationships=[Relationship(person=teammate(row.created_by_id), touches=row.touches, last_at=row.last_at) for row in closest],
        next_meeting=NextMeeting(id=upcoming.id, title=upcoming.title or "Meeting", at=upcoming.scheduled_at) if upcoming else None,
        meetings_held_90d=held or 0,
    )
