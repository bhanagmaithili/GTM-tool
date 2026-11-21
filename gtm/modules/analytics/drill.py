"""What is behind each count on a rep's own page (Rakesh, 12 Nov): the accounts, people or deals it counts.

A count and the list a click opens are the same set. The set is worked out here, once per step, and the page's count is its length
(``funnel.build_steps``, ``mine``); the Accounts, Prospects and Deals pages filter by the same set (``drill_links.py``). Calls and emails
are held as they are counted (``reach.Work.events``), so their list is the pass that counted them.

Not linked, because no list can reproduce them: ``sourced`` (Researched) belongs to the team's page and has no rep, and nothing here
covers a figure that is a target, a ratio or a score.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import milestones as steps
from gtm.modules.analytics import reach as reach_rules
from gtm.modules.analytics.facts import deal_facts
from gtm.modules.analytics.journey_tables import accounts, plan_people, users
from gtm.modules.analytics.reach import Reach
from gtm.modules.analytics.vocabulary import Stages, geography_of
from gtm.modules.analytics.window import Window

Kind = Literal["accounts", "people", "deals"]
ActivityKind = Literal["calls", "emails", "email_replies", "email_bounced", "linkedin_connects", "linkedin_accepted", "linkedin_messages", "linkedin_replies", "responded"]
_WANTED = {"calls": "call", "emails": "email", "email_replies": "email_reply", "email_bounced": "email_bounced", "linkedin_connects": "linkedin_connect", "linkedin_accepted": "linkedin_connect", "linkedin_messages": "linkedin_message", "linkedin_replies": "linkedin_reply"}
Tone = Literal["positive", "negative"]
DEAL_STEPS = ("meeting", "demo_done", "qualified", "poc", "commercial", "won")
# Each linkable measure and the page it opens: the funnel's steps by their key, and the tiles that count something else.
KINDS: dict[str, Kind] = {
    "assigned": "accounts", "prospected": "accounts", "reached": "accounts", "responded": "accounts", "touched": "accounts", "team_touched": "accounts",
    **dict.fromkeys(DEAL_STEPS, "deals"),
    "new_meetings": "deals", **{f"team_{key}": "accounts" for key in ("new_accounts", "assigned", "prospected", "reached", "responded")}, **{f"team_{key}": "deals" for key in DEAL_STEPS}, "team_people_reached": "people", "team_people_responded": "people", "team_people_positive": "people", "team_people_negative": "people", "people_reached": "people", "people_responded": "people", "people_positive": "people", "people_negative": "people",
}  # fmt: skip


@dataclass(frozen=True)
class Who:
    id: uuid.UUID
    name: str
    role: str


async def who(session: AsyncSession, me: uuid.UUID) -> Who:
    """The plan's role for this person, else their account role: the role their numbers are credited by."""
    plan_role = await session.scalar(select(plan_people.c.plan_role).where(plan_people.c.user_id == me, plan_people.c.active.is_(True)))
    person = (await session.execute(select(users.c.name, users.c.role).where(users.c.id == me))).one()
    return Who(me, person.name or "", plan_role or person.role or "")


async def live_accounts(session: AsyncSession) -> set[uuid.UUID]:
    return set(await session.scalars(select(accounts.c.id).where(accounts.c.deleted_at.is_(None), accounts.c.merged_into_id.is_(None))))


async def account_sets(session: AsyncSession, window: Window, reps: list[uuid.UUID], geographies: set[str]) -> dict[str, set[uuid.UUID]]:
    """The accounts created, given to an SDR and prospected in the period, for these reps (or everyone's)."""
    rows = (await session.execute(
        select(accounts.c.id, accounts.c.assigned_to_id, accounts.c.sdr_id, accounts.c.region, accounts.c.created_at, accounts.c.sdr_assigned_at, accounts.c.prospected_at)
        .where(accounts.c.deleted_at.is_(None), accounts.c.merged_into_id.is_(None))
    )).all()  # fmt: skip
    mine = [row for row in rows if (not reps or row.assigned_to_id in reps or row.sdr_id in reps) and (not geographies or geography_of(row.region) in geographies)]
    return {
        "new_accounts": {row.id for row in mine if row.created_at in window},
        "assigned": {row.id for row in mine if row.sdr_assigned_at in window},
        "prospected": {row.id for row in mine if row.prospected_at in window},
    }


def reach_accounts(reach: Reach, reps: list[uuid.UUID], which: Literal["reached", "responded"], live: set[uuid.UUID] | None = None) -> set[uuid.UUID]:
    """The accounts these reps reached, or heard back from, in the period (``live``: leaving out deleted and merged ones)."""
    found = reach.accounts_of(getattr(reach.everyone(reps), which))
    return found if live is None else found & live


def people_ids(reach: Reach, me: uuid.UUID, which: Literal["reached", "responded"], live: set[uuid.UUID]) -> set[uuid.UUID]:
    """The people this rep reached, or heard back from, leaving out those at a deleted or merged account."""
    work = reach.by_rep.get(me) or reach_rules.Work()
    return {contact for contact in getattr(work, which) if (account := reach.people[contact].account) is None or account in live}


def outcome_of(reach: Reach, found: set[uuid.UUID], key: str) -> set[uuid.UUID]:
    """Of the people who answered, those whose reply was positive, or negative (a no or an opt-out): the lines under the Responded tile."""
    wanted = "positive" if key == "people_positive" else "negative"
    return {contact for contact in found if reach.tone_of(contact) == wanted}


async def ids_for(session: AsyncSession, key: str, window: Window, stages: Stages, *, me: uuid.UUID, role: str) -> set[uuid.UUID]:
    """The ids behind one measure on this person's page: accounts, people or deals, by ``KINDS[key]``."""
    one = [(me, role)]
    if key in ("touched", "team_touched"):  # accounts with an outbound touch (S-1.1): the Activity count's own set
        return set((await reach_rules.load(session, window.start, window.end, stages)).everyone([] if key == "team_touched" else [me]).touched)
    if key in ("assigned", "prospected"):
        return (await account_sets(session, window, [me], set()))[key]
    if key in ("reached", "responded"):
        return reach_accounts(await reach_rules.load(session, window.start, window.end, stages), [me], key, await live_accounts(session))  # type: ignore[arg-type]
    if key in ("people_reached", "people_responded", "people_positive", "people_negative"):
        reach = await reach_rules.load(session, window.start, window.end, stages)
        found = people_ids(reach, me, "reached" if key == "people_reached" else "responded", await live_accounts(session))
        return outcome_of(reach, found, key) if key in ("people_positive", "people_negative") else found
    if key.startswith("team_") and key.removeprefix("team_") in ("new_accounts", "assigned", "prospected", "reached", "responded", *DEAL_STEPS):
        step = key.removeprefix("team_")  # the Funnel's own rows: the whole team's, the same sets as the step counts
        if step in ("new_accounts", "assigned", "prospected"):
            return (await account_sets(session, window, [], set()))[step]
        if step in ("reached", "responded"):
            return reach_accounts(await reach_rules.load(session, window.start, window.end, stages), [], step, await live_accounts(session))  # type: ignore[arg-type]
        return steps.first_ids(await steps.milestones(session, await deal_facts(session, stages, reps=[], geographies=set())), step, window)
    if key.startswith("team_"):
        reach = await reach_rules.load(session, window.start, window.end, stages)
        found = team_people(reach, "reached" if key == "team_people_reached" else "responded", await live_accounts(session))
        return outcome_of(reach, found, key.removeprefix("team_")) if key in ("team_people_positive", "team_people_negative") else found
    items = await steps.milestones(session, await deal_facts(session, stages, reps=[], geographies=set()))
    if key == "new_meetings":
        return steps.new_ids(items, "meeting", window, me, role)
    if key in DEAL_STEPS:
        return steps.deal_ids(items, key, window, one)
    raise KeyError(key)


async def events(session: AsyncSession, kind: ActivityKind, window: Window, stages: Stages, *, me: uuid.UUID | None, connected: bool = False, tone: Tone | None = None, within: set[uuid.UUID] | None = None) -> list[reach_rules.Event]:
    """Every call, email or LinkedIn touch counted for this person in the period, newest first: each tile's number is this list's length.

    ``tone``: of the people who wrote back, those whose latest outcome is positive, or negative (a no or an opt-out): the lines under Replies.
    ``me`` None: the whole team's (every rep, and the touches nobody's number holds): the team line's number is this list's length.
    """
    if me is None:
        reach = await reach_rules.load(session, window.start, window.end, stages, keep=reach_rules.ANYONE, keep_unassigned=True, within=within)
        work = team_work(reach)
    else:
        reach = await reach_rules.load(session, window.start, window.end, stages, keep=me, within=within)
        work = reach.by_rep.get(me) or reach_rules.Work()
    wanted = _WANTED.get(kind, "")
    if kind == "responded":
        found = responded_lines(work)
        if me is None:  # the team line counts the people it lists (the people list leaves out those at a deleted or merged account)
            live = await live_accounts(session)
            found = [event for event in found if event.contact_id in reach.people and ((account := reach.people[event.contact_id].account) is None or account in live)]
    else:
        found = [event for event in work.events if event.channel == wanted and (event.connected or not connected) and (event.accepted or kind != "linkedin_accepted")]
    if tone:
        found = by_tone(found, tone, reach.people)
    return sorted(found, key=lambda event: event.at, reverse=True)


def by_tone(found: list[reach_rules.Event], tone: str, known) -> list[reach_rules.Event]:
    """The lines of one tone, each person once by their LATEST answer on that channel (a person with two connected calls is one in the count, so one line here)."""
    latest: dict[tuple[str, uuid.UUID], reach_rules.Event] = {}
    for event in sorted(found, key=lambda event: event.at):
        if event.contact_id in known and event.tone:
            latest[(event.channel, event.contact_id)] = event
    return [event for event in latest.values() if event.tone == tone]


def team_people(reach: Reach, which: Literal["reached", "responded"], live: set[uuid.UUID]) -> set[uuid.UUID]:
    """The people anyone on the team reached, or heard back from (each once), leaving out those at a deleted or merged account: the team line's People reached and Responded."""
    return {contact for contact in getattr(reach.everyone([]), which) if (account := reach.people[contact].account) is None or account in live}


def team_work(reach: Reach) -> reach_rules.Work:
    """Everyone's work in one: the counts and people sets as ``Reach.everyone`` adds them, and every held event. A person who wrote back to two reps has one reply line (the latest), as the team counts them once."""
    total = reach.everyone([])
    events = [event for work in reach.by_rep.values() for event in work.events]
    latest: dict[tuple[str, uuid.UUID], reach_rules.Event] = {}
    kept = []
    for event in sorted(events, key=lambda event: event.at):
        if event.channel in ("email_reply", "linkedin_reply") and event.contact_id is not None:
            latest[(event.channel, event.contact_id)] = event
        else:
            kept.append(event)
    total.events = [*kept, *latest.values()]
    return total


def responded_lines(work: reach_rules.Work) -> list[reach_rules.Event]:
    """One line per person who answered by any channel (a connected call, an email back, a LinkedIn reply), the latest answer: the Responded number is this list's length."""
    answers = [event for event in work.events if event.contact_id in work.responded and ((event.channel == "call" and event.connected) or event.channel in ("email_reply", "linkedin_reply"))]
    latest: dict[uuid.UUID, reach_rules.Event] = {}
    for event in sorted(answers, key=lambda event: event.at):
        if event.contact_id is not None:
            latest[event.contact_id] = event
    return list(latest.values())
