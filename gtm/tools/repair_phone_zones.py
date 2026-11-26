"""Put right a time zone that was a guess and disagrees with the phone's country (an Australian mobile tagged US Eastern because the company's HQ is Boston). Shows what it would do unless told to apply.

Who: a prospect whose zone is only inferred or a default (never verified, never set by hand), with a phone of the chosen country (default +61), whose zone is not one that country can be in.
How: the zone the app now infers (a company HQ counts only inside the phone's country), else the phone's own default marked as a guess. Everything else is left alone.

    python -m gtm.tools.repair_phone_zones                     # counts and a sample, changing nothing
    python -m gtm.tools.repair_phone_zones --prefix +61        # the country code (default +61)
    python -m gtm.tools.repair_phone_zones --apply             # write them
"""
from __future__ import annotations

import argparse
import asyncio
from typing import Any

from sqlalchemy import select

import gtm.app  # noqa: F401  so every table is known
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects import zone_trust
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.prospects.timezones import infer_timezone_with_source, location_of, phone_candidate_zones
from gtm.platform.db import get_engine, get_session_factory
from gtm.platform.types import utc_now_naive

PREFIX = "+61"
SAMPLE = 8
GUESSES = (zone_trust.INFERRED, zone_trust.FALLBACK)


def proposal(person: Any, account: Any) -> tuple[str, str] | None:
    """(zone, source) when this person's zone is a guess the phone's country rules out; else None."""
    if zone_trust.source_of(person) not in GUESSES or not person.timezone:
        return None
    allowed = phone_candidate_zones(person.phone)
    if not allowed or person.timezone in allowed:
        return None
    zone, source = infer_timezone_with_source(
        phone=person.phone, contact_location=location_of(person), company_hq=account.headquarters if account else None,
        company_region=account.region if account else None, company_name=account.name if account else None,
    )  # fmt: skip
    if not zone or zone not in allowed:
        return None
    return zone, source or zone_trust.FALLBACK


async def run(session: Any, *, apply: bool, prefix: str = PREFIX) -> list[str]:
    rows = (await session.execute(
        select(P, AccountRecord).outerjoin(AccountRecord, AccountRecord.id == P.company_id)
        .where(P.phone.like(f"{prefix}%"), P.timezone_source.is_distinct_from(zone_trust.VERIFIED))
    )).all()  # fmt: skip
    planned = [(person, found) for person, account in rows if (found := proposal(person, account))]
    sample = [f"{person.id} {person.timezone} -> {zone} ({source})" for person, (zone, source) in planned[:SAMPLE]]
    if apply:
        now = utc_now_naive()
        for person, (zone, source) in planned:
            person.timezone, person.timezone_source, person.updated_at = zone, source, now
        await session.commit()
    lines = [f"Phone-country time zone repair for {prefix} ({'applied' if apply else 'dry run, nothing changed'}): {len(planned)} of {len(rows)} prospects."]
    lines.extend(f"  e.g. {line}" for line in sample)
    return lines


async def main(apply: bool, prefix: str) -> None:
    async with get_session_factory()() as session:
        lines = await run(session, apply=apply, prefix=prefix)
        if not apply:
            await session.rollback()
    print("\n".join(lines))
    await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write the repairs (default: show only)")
    parser.add_argument("--prefix", default=PREFIX, help="country code to look at (default +61)")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.prefix))
