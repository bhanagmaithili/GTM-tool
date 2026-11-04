"""Fill unknown and fallback time zones (spec 53.6). Shows what it would do unless told to apply.

Who: every prospect with no time zone, or only a default guess (zone_trust.FALLBACK). A verified zone is never touched,
nor one worked out from real evidence. In this order: people in an active campaign, then people with a phone, then the
rest. How: where they are (their LinkedIn or sheet location), their phone's area code, their company's HQ, as the app
infers anywhere else; a result that is itself only a default isn't used. Each repaired value is marked inferred. Running
campaigns keep the zone they were placed with (Rakesh, 4 Nov); people added to a campaign afterwards get the new one.

The dry run is read-only (SELECTs), and prints the counts before and after for the handoff doc. --apply waits for
Rakesh's own word.

    python -m gtm.tools.repair_timezones              # counts and a sample, changing nothing
    python -m gtm.tools.repair_timezones --apply      # write them, campaign contacts first
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects import zone_trust
from gtm.modules.prospects.lifecycle import in_campaign
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.prospects.timezones import infer_timezone_with_source, location_of
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive

GROUPS = ("campaign", "phone", "rest")
LABELS = {"campaign": "In an active campaign", "phone": "With a phone", "rest": "Everyone else"}
SAMPLE = 5
BATCH = 500


@dataclass
class Tally:
    unknown: int = 0
    fixed: int = 0
    sample: list[str] = field(default_factory=list)

    @property
    def after(self) -> int:
        return self.unknown - self.fixed


def _group(person: Any, campaign: bool) -> str:
    return "campaign" if campaign else "phone" if (person.phone or "").strip() else "rest"


def proposal(person: Any, account: Any) -> str | None:
    """The zone the evidence gives, when it's better than a default; else None."""
    zone, source = infer_timezone_with_source(
        phone=person.phone, contact_location=location_of(person), company_hq=account.headquarters if account else None,
        company_region=account.region if account else None, company_name=account.name if account else None,
    )  # fmt: skip
    return zone if zone and source == zone_trust.INFERRED else None


async def run(session: Any, *, apply: bool) -> tuple[dict[str, Tally], list[str]]:
    rows = (await session.execute(
        select(P, AccountRecord, in_campaign().label("campaign")).outerjoin(AccountRecord, AccountRecord.id == P.company_id)
        .where(zone_trust.unknown_sql(P), P.timezone_source.is_distinct_from(zone_trust.VERIFIED))
    )).all()  # fmt: skip
    tallies = {group: Tally() for group in GROUPS}
    planned: list[tuple[str, Any, str]] = []
    for person, account, campaign in rows:
        if zone_trust.source_of(person) == zone_trust.VERIFIED:
            continue
        group = _group(person, bool(campaign))
        tallies[group].unknown += 1
        zone = proposal(person, account)
        if zone is None:
            continue
        tallies[group].fixed += 1
        planned.append((group, person, zone))
        if len(tallies[group].sample) < SAMPLE:
            tallies[group].sample.append(f"{person.id} {person.timezone or 'none'} -> {zone}")
    if apply:
        now = utc_now_naive()
        planned.sort(key=lambda item: GROUPS.index(item[0]))
        for index, (_group_name, person, zone) in enumerate(planned, start=1):
            person.timezone, person.timezone_source, person.updated_at = zone, zone_trust.INFERRED, now
            if index % BATCH == 0:
                await session.commit()
        await session.commit()
    lines = [f"Time zone repair ({'applied' if apply else 'dry run, nothing changed'}):"]
    for group in GROUPS:
        tally = tallies[group]
        lines.append(f"  {LABELS[group]}: unknown {tally.unknown} before, {tally.after} after ({tally.fixed} repaired)")
        lines.extend(f"    e.g. {line}" for line in tally.sample)
    total = sum(tally.unknown for tally in tallies.values())
    lines.append(f"  All: unknown {total} before, {total - sum(tally.fixed for tally in tallies.values())} after")
    return tallies, lines


async def main(apply: bool) -> None:
    async with get_session_factory()() as session:
        _, lines = await run(session, apply=apply)
        if not apply:
            await session.rollback()
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Write the repairs. Only on Rakesh's word.")
    asyncio.run(main(parser.parse_args().apply))
