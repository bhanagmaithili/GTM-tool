"""
Contact timezone inference.

Pure-Python, deterministic, offline. Given a Contact + its Company, returns
an IANA timezone string like "Europe/London" or None when we can't make a
confident call.

Strategy, in priority order:
  1. Explicit prospect location from the source data.
  2. Phone country code:
       +44 → Europe/London
       +91 → Asia/Kolkata
       +61 → Australia/Sydney
       ... full map below
  3. NANP phone (+1) area code lookup — splits US/Canada into the 4 US
     mainland zones plus Hawaii, Alaska, Atlantic, and Eastern Canadian
     zones. Area-code range source: NANPA, 2025 snapshot.
  4. Company headquarters / region string when no prospect-level signal is
     available.
  5. Country-level phone defaults for ambiguous multi-zone ranges when the
     number cannot be narrowed further.

Returns None if we have nothing usable. Callers should treat None as
"leave the column null; the rep will fill it manually if needed".

The tables live in timezone_data.py; legacy app/services/timezone_infer.py
is the original, and tests/gtm/test_gtm_prospects_rules.py keeps the two in step.
"""
from __future__ import annotations

import re
from functools import lru_cache
from importlib import resources
from typing import Any, Optional

import phonenumbers
from phonenumbers import timezone as phone_timezone

from gtm.modules.prospect_runs.vocabulary import PROSPECTING_KEY
from gtm.modules.prospects.timezone_data import (
    COUNTRY_CODE_TO_ZONE,
    MULTI_ZONE_COUNTRIES,
    PREFERRED_IANA_ZONE,
    NANP_AREA_CODE_ZONE,
    NANP_DEFAULT,
    HQ_KEYWORD_TO_ZONE,
    LOCATION_COUNTRY_TO_ZONE,
    US_STATE_CODE_TO_ZONE,
)


_PLACE_HEADER = re.compile(r"location|city|region|country|state|geography", re.I)


def _normalize_phone(phone: Optional[str]) -> str:
    if not phone:
        return ""
    # Keep + and digits; strip spaces, dashes, parentheses.
    return re.sub(r"[^\d+]", "", phone.strip())


def _match_country_code(digits: str) -> Optional[str]:
    """Longest-prefix match against COUNTRY_CODE_TO_ZONE / multi-zone set.

    Returns the full code string like "+44" or None. Tries 4-char prefix
    first (e.g. "+598"), then 3, then 2 — longer codes win to avoid "+5"
    matching "+598"."""
    if not digits.startswith("+"):
        return None
    # Try longest first. Codes in our tables range 2-4 chars including "+".
    for length in (4, 3, 2):
        prefix = digits[:length]
        if prefix in COUNTRY_CODE_TO_ZONE or prefix in MULTI_ZONE_COUNTRIES:
            return prefix
    return None


def _infer_from_nanp(digits: str) -> str:
    """Given a digits-only +1 number, extract the 3-digit area code and
    look up the zone. Returns NANP_DEFAULT if the area code isn't in our
    table."""
    # Strip the +1 prefix, grab next 3 digits.
    rest = digits.removeprefix("+1").removeprefix("1")
    area = rest[:3]
    return NANP_AREA_CODE_ZONE.get(area, NANP_DEFAULT)


def _infer_from_region_text(text: str) -> Optional[str]:
    """Scan keywords in company HQ / region strings. Case-insensitive."""
    if not text:
        return None
    lowered = f" {text.lower()} "  # pad so " uk " keyword works
    for needle, zone in HQ_KEYWORD_TO_ZONE:
        if needle in lowered:
            return zone
    return None


def infer_timezone_from_phone(phone: Optional[str]) -> Optional[str]:
    """Return the strongest phone-derived IANA timezone, if available (spec 53.6: with its trust, see ``phone_zone``)."""
    return phone_zone(phone)[0]


def phone_zone(phone: Optional[str]) -> tuple[Optional[str], bool]:
    """The phone's zone, and whether it's only a default (spec 53.6 fallback): an unknown +1 area code, or a country
    default for a country with several zones.

    libphonenumber handles NANP area codes and country metadata more reliably
    than a hand-maintained table. Mobile ranges can legitimately map to
    several zones (for example UK Crown dependencies or all of Australia), so
    those fall back to the conservative country defaults below.
    """
    digits = _normalize_phone(phone)
    if not digits.startswith("+"):
        return None, False

    # Store the country's own canonical zone for single-zone calling codes.
    # libphonenumber sometimes returns an offset-equivalent representative
    # locality (for example America/Chicago for Nicaragua), which is useful
    # for call timing but misleading in prospect data and filters.
    code = _match_country_code(digits)
    if code and code not in MULTI_ZONE_COUNTRIES:
        return COUNTRY_CODE_TO_ZONE[code], False

    try:
        parsed = phonenumbers.parse(digits, None)
        if phonenumbers.is_possible_number(parsed):
            zones = tuple(
                PREFERRED_IANA_ZONE.get(zone, zone)
                for zone in phone_timezone.time_zones_for_number(parsed)
                if zone and zone != "Etc/Unknown"
            )
            if len(zones) == 1:
                return zones[0], False
    except phonenumbers.NumberParseException:
        pass

    if code == "+1":
        area = digits.removeprefix("+1")[:3]
        return NANP_AREA_CODE_ZONE.get(area, NANP_DEFAULT), area not in NANP_AREA_CODE_ZONE
    if code in COUNTRY_DEFAULTS:
        return COUNTRY_DEFAULTS[code], True
    return None, False


@lru_cache(maxsize=1)
def _zones_by_country() -> dict[str, frozenset[str]]:
    """Every IANA zone of each country (ISO code), from the tz database's own zone.tab; empty when the file isn't there."""
    try:
        text = (resources.files("tzdata.zoneinfo") / "zone.tab").read_text(encoding="utf-8")
    except (ModuleNotFoundError, FileNotFoundError, OSError):
        return {}
    found: dict[str, set[str]] = {}
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and not line.startswith("#"):
            found.setdefault(parts[0], set()).add(parts[2])
    return {code: frozenset(zones) for code, zones in found.items()}


def _country_zones(region: Optional[str]) -> frozenset[str]:
    return _zones_by_country().get(region or "", frozenset())


def phone_candidate_zones(phone: Optional[str]) -> frozenset[str]:
    """Every zone the phone's country (or area) can be in, or empty when the number says nothing: what a company's HQ must fall inside to
    count against a phone that only gave a default (an Australian mobile is not in Boston because its employer is)."""
    digits = _normalize_phone(phone)
    if not digits.startswith("+"):
        return frozenset()
    try:
        parsed = phonenumbers.parse(digits, None)
        if not phonenumbers.is_possible_number(parsed):
            return frozenset()
        found = {PREFERRED_IANA_ZONE.get(zone, zone) for zone in phone_timezone.time_zones_for_number(parsed) if zone and zone != "Etc/Unknown"}
        return frozenset(found | _country_zones(phonenumbers.region_code_for_number(parsed)))  # the library lists canonical zones only (no Melbourne for Australia)
    except phonenumbers.NumberParseException:
        return frozenset()


def infer_timezone_from_location(location: Optional[str]) -> Optional[str]:
    """Return a zone from an explicit prospect location string."""
    if not location:
        return None

    normalized = f" {re.sub(r'[^a-z0-9]+', ' ', location.lower()).strip()} "
    country_zones = {
        zone
        for country, zone in LOCATION_COUNTRY_TO_ZONE
        if f" {country} " in normalized
    }
    if len(country_zones) > 1:
        return None

    comma_parts = [part.strip().upper() for part in location.split(",")]
    for part in comma_parts:
        if part in US_STATE_CODE_TO_ZONE:
            return US_STATE_CODE_TO_ZONE[part]
    return _infer_from_region_text(location)


def location_of(contact: Any) -> Optional[str]:
    """Where prospecting or an imported sheet said this person is."""
    data = getattr(contact, "enrichment_data", None)
    data = data if isinstance(data, dict) else {}
    found = (data.get(PROSPECTING_KEY) or {}).get("location") if isinstance(data.get(PROSPECTING_KEY), dict) else None
    if found:
        return str(found)
    extra = data.get("sheet_extra") if isinstance(data.get("sheet_extra"), dict) else {}
    return next((str(value) for header, value in extra.items() if value and _PLACE_HEADER.search(str(header))), None)


# Multi-zone countries' defaults when nothing narrows the number down: a guess, so a fallback (53.6).
COUNTRY_DEFAULTS = {"+61": "Australia/Sydney", "+55": "America/Sao_Paulo", "+7": "Europe/Moscow"}

_US_WORDS = ("united states", "usa", "north america", "america")
_EUROPE_WORDS = ("united kingdom", "uk", "europe", "emea", "eu", "ireland", "germany", "france", "netherlands", "spain")


def their_zone(contact: Any, account: Any) -> Optional[str]:
    """Their own, else where they are, else their phone, else their company's HQ, else New York for the US and London for the UK and EU (spec 22.3, 40.9 and 41.3)."""
    if contact.timezone:
        return contact.timezone
    inferred = infer_timezone(phone=contact.phone, contact_location=location_of(contact), company_hq=account.headquarters if account else None, company_region=account.region if account else None, company_name=account.name if account else None)
    if inferred:
        return inferred
    region = f"{(account.region or '') if account else ''} {(account.headquarters or '') if account else ''}".lower()
    if any(word in region for word in _US_WORDS):
        return "America/New_York"
    if any(word in region for word in _EUROPE_WORDS):
        return "Europe/London"
    return None


def infer_timezone_with_source(
    *,
    phone: Optional[str],
    contact_location: Optional[str] = None,
    company_hq: Optional[str] = None,
    company_region: Optional[str] = None,
    company_name: Optional[str] = None,
) -> tuple[Optional[str], Optional[str]]:
    """``infer_timezone``, with how far to trust it (spec 53.6): inferred, or fallback when the phone only gave a default."""
    location_zone = infer_timezone_from_location(contact_location)
    if location_zone:
        return location_zone, "inferred"
    zone, default = phone_zone(phone)
    if zone and not default:
        return zone, "inferred"
    # A phone that only gives a default is the last resort: the company's HQ is real evidence, but only where the phone's country can be.
    allowed = phone_candidate_zones(phone) if zone else frozenset()
    for text in (company_hq, company_region, company_name):
        found = _infer_from_region_text(text or "")
        if found and (not allowed or found in allowed):
            return found, "inferred"
    return (zone, "fallback") if zone else (None, None)


def infer_timezone(
    *,
    phone: Optional[str],
    contact_location: Optional[str] = None,
    company_hq: Optional[str] = None,
    company_region: Optional[str] = None,
    company_name: Optional[str] = None,
) -> Optional[str]:
    """Return an IANA timezone string, or None if we can't make a call.

    Priority:
      1. Explicit prospect location
      2. Phone metadata → exact area/country timezone when available
      3. Ambiguous mobile ranges → conservative country default
      4. No usable phone → company region text fallback
      5. None (caller should leave the DB column null)
    """
    location_zone = infer_timezone_from_location(contact_location)
    if location_zone:
        return location_zone

    # Phone country/area code is per-prospect evidence. It must win over a
    # global company's headquarters; that fallback previously mislabeled
    # Australian and European employees as US prospects.
    phone_zone = infer_timezone_from_phone(phone)
    if phone_zone:
        return phone_zone

    # Company fallback when no per-prospect evidence is available.
    for text in (company_hq, company_region, company_name):
        zone = _infer_from_region_text(text or "")
        if zone:
            return zone

    return None
