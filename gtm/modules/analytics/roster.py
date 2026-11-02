"""Who the team views have a row for: everyone on the sales plan, even at zero, and anyone else who sells."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.journey_tables import open_deals, plan_people, users
from gtm.modules.analytics.reach import Reach
from gtm.modules.analytics.vocabulary import Stages

# A shared login and the developers' accounts hold records but aren't anyone's numbers.
NOT_PEOPLE = {"agency", "superadmin"}


@dataclass(frozen=True)
class Member:
    id: uuid.UUID
    name: str
    role: str


@dataclass(frozen=True)
class Roster:
    plan: list[Member]
    others: list[Member]
    inactive: frozenset[uuid.UUID]

    @property
    def everyone(self) -> list[Member]:
        return [*self.plan, *self.others]


async def load(session: AsyncSession, reach: Reach, stages: Stages) -> Roster:
    people = (await session.execute(select(users.c.id, users.c.name, users.c.email, users.c.role, users.c.is_active))).all()
    plan_roles = dict((await session.execute(select(plan_people.c.user_id, plan_people.c.plan_role).where(plan_people.c.active.is_(True)))).all())
    holding = {
        row[0] for row in (await session.execute(
            select(open_deals.c.assigned_to_id).where(open_deals.c.deleted_at.is_(None), open_deals.c.pipeline_type == "deal", open_deals.c.stage.in_(stages.open))
        )).all()
    }  # fmt: skip
    # Mail landing in someone's inbox isn't selling; reaching out or holding a deal is.
    worked = {rep for rep, work in reach.by_rep.items() if work.reached}
    active = [person for person in people if person.is_active is not False]
    named = lambda person: person.name or person.email or "Unnamed"  # noqa: E731
    return Roster(
        plan=sorted((Member(p.id, named(p), plan_roles[p.id]) for p in active if p.id in plan_roles), key=lambda m: m.name),
        others=sorted(
            (Member(p.id, named(p), p.role or "") for p in active if p.id not in plan_roles and p.role and p.role not in NOT_PEOPLE and (p.id in holding or p.id in worked)),
            key=lambda m: m.name,
        ),
        inactive=frozenset(person.id for person in people if person.is_active is False),
    )


def pairs(members: Iterable[Member]) -> list[tuple[uuid.UUID, str]]:
    return [(member.id, member.role) for member in members]
