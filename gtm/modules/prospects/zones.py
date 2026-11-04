"""Where in the world someone is, for the Prospects filter (spec 41.1): their stored time zone, in a few groups a rep thinks in."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects import repo, zone_trust
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.prospects.schemas import TheirTime, ZoneCount
from gtm.modules.prospects.timezones import their_zone

REGIONS: dict[str, str] = {
    "us_pacific": "US Pacific", "us_mountain": "US Mountain", "us_central": "US Central", "us_eastern": "US Eastern", "canada": "Canada", "uk_ireland": "UK and Ireland",
    "europe": "Europe", "india": "India", "apac": "Asia Pacific", "other": "Other", "unknown": "Unknown",
}  # fmt: skip
_EXACT = {
    "America/Los_Angeles": "us_pacific", "US/Pacific": "us_pacific", "America/Phoenix": "us_mountain", "America/Denver": "us_mountain", "America/Boise": "us_mountain", "US/Mountain": "us_mountain", "US/Arizona": "us_mountain",
    "America/Chicago": "us_central", "US/Central": "us_central", "America/Menominee": "us_central", "America/New_York": "us_eastern", "America/Detroit": "us_eastern", "US/Eastern": "us_eastern",
    "Europe/London": "uk_ireland", "Europe/Dublin": "uk_ireland", "Europe/Belfast": "uk_ireland", "Asia/Kolkata": "india", "Asia/Calcutta": "india",
}  # fmt: skip
_PREFIXES = (
    ("America/Indiana/", "us_eastern"), ("America/Kentucky/", "us_eastern"), ("America/North_Dakota/", "us_central"), ("Europe/", "europe"), ("Asia/", "apac"), ("Australia/", "apac"), ("Pacific/", "apac"),
)  # fmt: skip
_CANADA = {"America/Toronto", "America/Vancouver", "America/Montreal", "America/Halifax", "America/Winnipeg", "America/Edmonton", "America/Regina", "America/St_Johns", "America/Calgary", "America/Moncton", "America/Whitehorse", "America/Yellowknife", "Canada/Eastern", "Canada/Pacific", "Canada/Central", "Canada/Mountain", "Canada/Atlantic"}
WORK_STARTS, WORK_ENDS = time(8), time(17, 30)


def _zone(name: str | None) -> ZoneInfo | None:
    try:
        return ZoneInfo(name) if name else None
    except (ZoneInfoNotFoundError, ValueError):
        return None


def region_of(name: str | None) -> str:
    if _zone(name) is None:
        return "unknown"
    if name in _EXACT:
        return _EXACT[name]
    if name in _CANADA:
        return "canada"
    return next((region for prefix, region in _PREFIXES if name.startswith(prefix)), "other")


def working_now(name: str | None, now: datetime) -> bool:
    """A weekday, 08:00 to 17:30 where they are."""
    zone = _zone(name)
    if zone is None:
        return False
    local = now.replace(tzinfo=ZoneInfo("UTC")).astimezone(zone)
    return local.weekday() < 5 and WORK_STARTS <= local.time() < WORK_ENDS


async def stored(session: AsyncSession) -> list[str | None]:
    return list((await session.scalars(select(distinct(P.timezone)))).all())


async def matching(session: AsyncSession, regions: tuple[str, ...], open_now: bool, now: datetime) -> tuple[tuple[str, ...], bool] | None:
    """The stored zones a filter means, and whether it takes people with none. None when there's no zone filter."""
    if not regions and not open_now:
        return None
    names = [name for name in await stored(session) if name]
    # A zone that isn't one is Unknown, like an empty one.
    chosen = [name for name in names if not regions or region_of(name) in regions]
    if open_now:
        chosen = [name for name in chosen if working_now(name, now)]
    return tuple(chosen), "unknown" in regions and not open_now


async def counts(session: AsyncSession, f: repo.ProspectFilters) -> list[ZoneCount]:
    """How many of the people the other filters leave are in each group."""
    guess = (zone_trust.source_sql(P) == zone_trust.FALLBACK).label("guess")
    stmt = repo.visible(replace(f, zone_names=None, zone_unknown=False)).with_only_columns(P.timezone, guess, func.count(distinct(P.id))).group_by(P.timezone, guess).order_by(None)
    totals: dict[str, int] = {}
    for name, guessed, count in (await session.execute(stmt)).tuples().all():
        region = "unknown" if guessed else region_of(name)
        totals[region] = totals.get(region, 0) + count
    return [ZoneCount(region=region, label=label, count=totals.get(region, 0)) for region, label in REGIONS.items()]


async def their_times(session: AsyncSession, emails: list[str]) -> list[TheirTime]:
    """Each address that's someone we know, and the zone they're in, for every compose window and card with several recipients (spec 41.2)."""
    wanted = {email.strip().lower() for email in emails if email and email.strip()}
    if not wanted:
        return []
    rows = (await session.execute(select(P, AccountRecord).outerjoin(AccountRecord, AccountRecord.id == P.company_id).where(func.lower(P.email).in_(wanted)))).all()
    found: dict[str, TheirTime] = {}
    for person, account in rows:
        address = (person.email or "").strip().lower()
        found.setdefault(address, TheirTime(email=address, prospect_id=person.id, name=person.name, timezone=their_zone(person, account)))
    return [found[address] for address in sorted(wanted) if address in found]
