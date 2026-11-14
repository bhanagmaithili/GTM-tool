"""How the team is working an account: how it's going, who's in the buying committee, and who on our side knows them.

How it's going is the engagement model every screen reads (``gtm.modules.engagement``): our touches and theirs,
the state and its reason, the trend. The committee counts each prospect's touches both ways; the teammate closest
to the account is the one with the most recent and frequent touches either way (recent ones weigh more), the way
Attio's "strongest connection" reads a team's communication history.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import CompoundSelect, String, column, func, select, table, union
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.schemas import AccountEngagement, CommitteeMember, CommitteeRole, Relationship
from gtm.modules.engagement import service, store
from gtm.modules.engagement.rules import Event
from gtm.modules.meetings.levels import seniority
from gtm.modules.prospects.vocabulary import ENTITY as PROSPECT
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.picklists import options
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive
from gtm.platform import workspace

_contacts = table(
    "contacts", column("id", UUID), column("company_id", UUID), column("first_name", String), column("last_name", String),
    column("title", String), column("persona", String), column("buying_role", String), column("prospect_status", String), column("sequence_status", String),
)  # fmt: skip
_deals = workspace.table("deals", column("id", UUID), column("company_id", UUID), column("deleted_at"))
_activities = table("activities", column("id", UUID), column("type", String), column("contact_id", UUID), column("deal_id", UUID), column("created_by_id", UUID), column("created_at"))

TOUCHES = ("call", "email", "linkedin", "meeting", "whatsapp", "imessage", "video_pitch")
RECENT, WINDOW = timedelta(days=14), timedelta(days=90)
UNKNOWN = "unknown"
# Every account needs these two (spec 20). Other roles show once someone's in them.
REQUIRED_ROLES = ("economic_buyer", "champion")
# Roles Prospecting 1 sets that the persona picklist doesn't have.
AGENT_ROLES = {
    "second_budget": ("Second budget", "Can fund it from another budget: revenue or presales"),
    "signer": ("Signer", "Signs the contract: the CFO or CEO"),
    "adjacent": ("Adjacent", "Near the buying group; a person approves them"),
}
# Someone a reviewer turned down, or who's kept out, isn't in the committee.
_NOT_IN_COMMITTEE = ("rejected", "suppressed")


def touched_since(cutoff: datetime) -> CompoundSelect:
    """The accounts touched since then, through their people or their deals, as one uncorrelated IN list."""
    a, c, d = _activities, _contacts, _deals
    by_people = select(c.c.company_id).select_from(a.join(c, c.c.id == a.c.contact_id)).where(a.c.created_at >= cutoff, a.c.type.in_(TOUCHES), c.c.company_id.is_not(None))
    by_deals = select(d.c.company_id).select_from(a.join(d, d.c.id == a.c.deal_id)).where(a.c.created_at >= cutoff, a.c.type.in_(TOUCHES), d.c.deleted_at.is_(None), d.c.company_id.is_not(None))
    return union(by_people, by_deals)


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


async def _committee(session: AsyncSession, account_id: uuid.UUID, people: dict[uuid.UUID, service.Tally]) -> tuple[list[CommitteeRole], int, int]:
    """The account's prospects under their buying roles, most engaged first: the role Prospecting 1 gave them, else their persona."""
    roles = {p.value: CommitteeRole(persona=p.value, label=p.label, hint=p.hint, people=[]) for p in await options(session, PROSPECT, "persona")}
    for value, (label, hint) in AGENT_ROLES.items():
        roles.setdefault(value, CommitteeRole(persona=value, label=label, hint=hint, people=[]))
    roles.setdefault(UNKNOWN, CommitteeRole(persona=UNKNOWN, label="Unknown", hint=None, people=[]))
    everyone = (await session.execute(select(_contacts).where(_contacts.c.company_id == account_id))).all()
    found = [person for person in everyone if person.prospect_status not in _NOT_IN_COMMITTEE]
    for person in found:
        seen = people.get(person.id, service.Tally())
        roles.get(person.buying_role or person.persona or UNKNOWN, roles[UNKNOWN]).people.append(
            CommitteeMember(
                id=person.id, name=" ".join(p for p in (person.first_name, person.last_name) if p) or "Unnamed prospect", title=person.title,
                seniority=seniority(person.title), rep_touches=seen.rep, responses=seen.client, last_touch_at=seen.last_at,
                last_response_at=seen.last_response_at, sequence_status=person.sequence_status,
            )  # fmt: skip
        )
    for role in roles.values():
        role.people.sort(key=lambda member: (-member.responses, -member.rep_touches, member.name))
    # The count is everyone, as the People tab lists them (Verify, 5 Nov: "See all 0 people" opened a tab of 8 rejected).
    return [role for role in roles.values() if role.people or role.persona in (*REQUIRED_ROLES, UNKNOWN)], len(everyone), len(everyone) - len(found)


async def _relationships(session: AsyncSession, events: list[Event], now: datetime) -> list[Relationship]:
    """The three teammates with the most touches either way in 90 days, the last two weeks weighing triple."""
    closest: dict[uuid.UUID, list] = {}
    counted: set[tuple[uuid.UUID, uuid.UUID | None]] = set()
    for event in events:
        record = event.activity_id or event.meeting_id
        if event.rep_id and event.counts and now - WINDOW <= event.at <= now and (event.rep_id, record) not in counted:
            counted.add((event.rep_id, record))  # a meeting or a picked-up call is one touch, not one per side
            entry = closest.setdefault(event.rep_id, [0, 0, event.at])
            age = now - event.at
            entry[0] += 3 if age <= RECENT else 2 if age <= timedelta(days=45) else 1
            entry[1] += 1
            entry[2] = max(entry[2], event.at)
    top = sorted(closest.items(), key=lambda item: (-item[1][0], -item[1][1]))[:3]
    ids = [user_id for user_id, _ in top]
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).all()) if ids else {}
    return [Relationship(person=PersonRef(id=user_id, name=names.get(user_id) or "Former teammate"), touches=n, last_at=last)
            for user_id, (_, n, last) in top]  # fmt: skip


async def account_engagement(session: AsyncSession, account_id: uuid.UUID) -> AccountEngagement:
    if not await session.scalar(select(AccountRecord.id).where(AccountRecord.id == account_id, AccountRecord.deleted_at.is_(None))):
        raise NotFound("This account doesn't exist or was deleted.")
    now = utc_now_naive()
    found = await store.account(session, account_id, now)
    committee, prospects, rejected = await _committee(session, account_id, service.tally(found.events, now))
    return AccountEngagement(
        engagement=await service.detail(session, found, now),
        committee=committee,
        missing_roles=[role.persona for role in committee if role.persona in REQUIRED_ROLES and not role.people],
        prospects=prospects,
        rejected=rejected,
        untouched=sum(1 for role in committee for member in role.people if not member.rep_touches),
        relationships=await _relationships(session, found.events, now),
    )
