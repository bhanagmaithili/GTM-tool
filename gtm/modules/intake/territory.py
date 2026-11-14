"""Where a lead's person is, as far as the lead can say, for the automatic SDR (R21 release 3, 14 Nov 2026).

Order, stop at the first that answers: (1) the lead's own country or time zone from the form; (2) the location lookup (MoltSets, then Exa: intake/location.py);
(3) the account's own country when the account is known; (4) the hour the lead arrived. Never Apollo, and a lead never waits for a location: the arrival hour always answers.
A US person goes round Mahesh, Will and Jacob (the "US" rotation in Settings > Lead routing); anyone else goes to the outside-US rotation (Dyuthith).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from gtm.modules.intake.routing import territory_of

US_NAMES = frozenset({"us", "usa", "u.s.", "u.s.a.", "united states", "united states of america", "america"})
US_ZONES = frozenset({
    "america/new_york", "america/chicago", "america/denver", "america/los_angeles", "america/phoenix", "america/anchorage", "america/detroit", "america/boise",
    "america/indiana/indianapolis", "america/kentucky/louisville", "pacific/honolulu",
})  # fmt: skip
# US working hours are 14:00 to 02:00 UTC (9 am Eastern to 6 pm Pacific, with the hour either side). Outside them it is the India / GMT working day or night, so the
# lead goes to the outside-US rotation; the hour the two overlap goes to the US rotation (Rakesh's defaults, 14 Nov).
US_FROM_UTC, US_TO_UTC = 13, 2


def from_form(country: str | None, raw: dict[str, Any] | None, us_countries: list[str]) -> tuple[str, str] | None:
    """(territory, how it was found) from what the form itself says, or None."""
    value = " ".join((country or "").split()).lower()
    if value:
        known = {c.lower() for c in us_countries} | US_NAMES
        return ("us" if value in known else "outside_us", f"the form says {country}")
    zone = next((str(raw[key]).strip() for key in ("timezone", "time_zone", "tz") if raw and raw.get(key)), "")
    if zone:
        return ("us" if zone.lower() in US_ZONES or zone.lower().startswith("us/") else "outside_us", f"the form's time zone {zone}")
    return None


def from_code(country_code: str | None) -> str | None:
    code = (country_code or "").strip().upper()
    return None if not code else ("us" if code == "US" else "outside_us")


def from_account(region: str | None, us_countries: list[str]) -> str | None:
    return territory_of(region, [*us_countries, *US_NAMES])


def from_arrival(arrived: datetime) -> str:
    hour = arrived.hour
    return "us" if hour >= US_FROM_UTC or hour < US_TO_UTC else "outside_us"
