"""Who an account could go to: the AE and SDR the Account Backlog and the Signals tab suggest (spec 6, P0 4 Nov).

AE: the account's own AE while they're active, else whoever has the fewest from the backlog.
SDR: the account's own SDR while they're active, else the SDR that AE most often works with, else whoever has the fewest accounts.
Each suggestion counts, so a list shares out evenly. Someone set not to take new accounts (Settings > Team) is never suggested.
"""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.calling.route import country_of
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.timezones import location_of
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.vocabulary import UNASSIGNED_STATUSES
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_a = SourcingAccountRecord
# The SDR who takes accounts whose prospects are mostly outside the US (Annie, 5 Nov). The rest go round the other SDRs.
INTERNATIONAL_SDR_EMAIL = "dyuthith@beacon.li"


def _fewest(people: dict[uuid.UUID, str], load: dict[uuid.UUID, int]) -> uuid.UUID | None:
    return min(people, key=lambda person: (load.get(person, 0), people[person].lower())) if people else None


@dataclass
class Suggester:
    people: dict[uuid.UUID, str]
    load: dict[uuid.UUID, int]
    owners: dict[uuid.UUID, uuid.UUID | None] = field(default_factory=dict)
    sdrs: dict[uuid.UUID, str] = field(default_factory=dict)
    sdr_load: dict[uuid.UUID, int] = field(default_factory=dict)
    sdr_owners: dict[uuid.UUID, uuid.UUID | None] = field(default_factory=dict)
    pairs: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)
    # Per account: its prospects whose country is known, and how many of those are outside the US.
    countries: dict[uuid.UUID, tuple[int, int]] = field(default_factory=dict)
    international_sdr: uuid.UUID | None = None

    def next_for(self, row: object) -> PersonRef | None:
        """The AE, for a row with a ``company_id``."""
        company_id = getattr(row, "company_id", None)
        owner = self.owners.get(company_id) if company_id else None
        chosen = owner if owner in self.people else _fewest(self.people, self.load)
        if chosen is None:
            return None
        self.load[chosen] = self.load.get(chosen, 0) + 1
        return PersonRef(id=chosen, name=self.people[chosen])

    def backlog_sdr_for(self, company_id: uuid.UUID | None) -> PersonRef | None:
        """A backlog account's SDR: its own if it has one still active. Otherwise the international SDR when MORE THAN HALF of its prospects
        with a known country are outside the US, else the others in turn (fewest accounts first, each suggestion counting). With no
        known country, or exactly half, it's the others in turn."""
        owner = self.sdr_owners.get(company_id) if company_id else None
        known, outside = self.countries.get(company_id, (0, 0)) if company_id else (0, 0)
        if owner in self.sdrs:
            chosen = owner
        elif self.international_sdr in self.sdrs and outside * 2 > known:
            chosen = self.international_sdr
        else:
            others = {person: name for person, name in self.sdrs.items() if person != self.international_sdr} or self.sdrs
            chosen = _fewest(others, self.sdr_load)
        if chosen is None:
            return None
        self.sdr_load[chosen] = self.sdr_load.get(chosen, 0) + 1
        return PersonRef(id=chosen, name=self.sdrs[chosen])

    def sdr_for(self, company_id: uuid.UUID | None, ae: PersonRef | None) -> PersonRef | None:
        owner = self.sdr_owners.get(company_id) if company_id else None
        paired = self.pairs.get(ae.id) if ae else None
        chosen = owner if owner in self.sdrs else paired if paired in self.sdrs else _fewest(self.sdrs, self.sdr_load)
        if chosen is None:
            return None
        self.sdr_load[chosen] = self.sdr_load.get(chosen, 0) + 1
        return PersonRef(id=chosen, name=self.sdrs[chosen])


async def suggester(session: AsyncSession, company_ids: Iterable[uuid.UUID | None]) -> Suggester:
    active = (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.role, UserRecord.email).where(UserRecord.is_active.is_(True), UserRecord.takes_new_accounts.is_(True), UserRecord.role.in_(("ae", "sdr"))))).all()
    people = {row.id: row.name for row in active if row.role == "ae"}
    sdrs = {row.id: row.name for row in active if row.role == "sdr"}
    load = dict((await session.execute(select(_a.assigned_ae_id, func.count()).where(_a.status.in_(("assigned", *UNASSIGNED_STATUSES)), _a.assigned_ae_id.is_not(None)).group_by(_a.assigned_ae_id))).tuples().all())
    live = AccountRecord.deleted_at.is_(None)
    sdr_load = dict((await session.execute(select(AccountRecord.sdr_id, func.count()).where(live, AccountRecord.sdr_id.is_not(None)).group_by(AccountRecord.sdr_id))).tuples().all())
    together = Counter({(row.assigned_to_id, row.sdr_id): row.n for row in (await session.execute(
        select(AccountRecord.assigned_to_id, AccountRecord.sdr_id, func.count().label("n")).where(live, AccountRecord.assigned_to_id.is_not(None), AccountRecord.sdr_id.in_(sdrs or [None])).group_by(AccountRecord.assigned_to_id, AccountRecord.sdr_id)
    )).all()})  # fmt: skip
    pairs: dict[uuid.UUID, uuid.UUID] = {}
    for (ae, sdr), _ in sorted(together.items(), key=lambda item: (-item[1], sdrs.get(item[0][1], "").lower())):
        pairs.setdefault(ae, sdr)
    wanted = {company for company in company_ids if company}
    owned = (await session.execute(select(AccountRecord.id, AccountRecord.assigned_to_id, AccountRecord.sdr_id).where(AccountRecord.id.in_(wanted)))).all() if wanted else []
    international = next((row.id for row in active if row.role == "sdr" and (row.email or "").lower() == INTERNATIONAL_SDR_EMAIL), None)
    return Suggester(people, load, {row.id: row.assigned_to_id for row in owned}, sdrs, sdr_load, {row.id: row.sdr_id for row in owned}, pairs, await _countries(session, wanted), international)


async def _countries(session: AsyncSession, company_ids: set[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    """For each account, how many of its prospects have a known country and how many of those are outside the US. A prospect's country is
    read as calling reads it: the number's own country code, else where prospecting said they are. Unknown is left out of both."""
    if not company_ids:
        return {}
    found: dict[uuid.UUID, tuple[int, int]] = {}
    rows = await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_(company_ids), ProspectRecord.prospect_status.is_distinct_from("rejected")))
    for person in rows:
        country = country_of(person.phone, location_of(person))
        if country is None:
            continue
        known, outside = found.get(person.company_id, (0, 0))
        found[person.company_id] = (known + 1, outside + (country != "US"))
    return found
