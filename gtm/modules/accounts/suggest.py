"""Who an account could go to, when someone is choosing its AE or SDR: its owner if still on the team, else the AE or SDR with
the fewest live accounts. An SDR goes first to the one who most often works with the chosen AE. Each suggestion counts, so a
list shares out evenly. Someone set not to take new accounts (Settings > Team) is never suggested. Only a suggestion: the person
choosing decides.
"""
from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef


@dataclass
class Suggester:
    people: dict[uuid.UUID, str]
    load: Counter = field(default_factory=Counter)
    pairs: Counter = field(default_factory=Counter)  # (ae, sdr): accounts they share

    def pick(self, current: uuid.UUID | None = None, *, with_ae: uuid.UUID | None = None, exclude: Iterable[uuid.UUID | None] = ()) -> PersonRef | None:
        left = {person: name for person, name in self.people.items() if person not in set(exclude)}
        if current in left:
            chosen = current
        elif not left:
            return None
        else:
            chosen = min(left, key=lambda person: (-self.pairs[(with_ae, person)] if with_ae else 0, self.load[person], left[person].lower()))
        self.load[chosen] += 1
        if with_ae:
            self.pairs[(with_ae, chosen)] += 1
        return PersonRef(id=chosen, name=self.people[chosen])

    def name_of(self, person: uuid.UUID | None) -> str | None:
        return self.people.get(person) if person else None


def _live():
    return (AccountRecord.deleted_at.is_(None),)


async def suggester(session: AsyncSession, *, sdr: bool) -> Suggester:
    """For the AE slot (``sdr`` False) or the SDR slot: active people of that role taking new accounts, and how many live accounts each has."""
    roles = ("sdr",) if sdr else ("ae",)
    people = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.role.in_(roles), UserRecord.is_active.is_(True), UserRecord.takes_new_accounts.is_(True)))).tuples().all())
    slot = AccountRecord.sdr_id if sdr else AccountRecord.assigned_to_id
    load = Counter(dict((await session.execute(select(slot, func.count()).where(slot.in_(list(people)), *_live()).group_by(slot))).tuples().all())) if people else Counter()
    pairs: Counter = Counter()
    if sdr and people:
        rows = await session.execute(select(AccountRecord.assigned_to_id, AccountRecord.sdr_id, func.count()).where(AccountRecord.sdr_id.in_(list(people)), AccountRecord.assigned_to_id.is_not(None), *_live()).group_by(AccountRecord.assigned_to_id, AccountRecord.sdr_id))
        pairs = Counter({(ae, person): count for ae, person, count in rows.tuples().all()})
    return Suggester(people, load, pairs)
