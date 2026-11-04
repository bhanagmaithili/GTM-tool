"""How far a prospect's time zone can be trusted (spec 53.6): verified, inferred or fallback.

* verified: a rep set it, or enrichment found it with a city.
* inferred: worked out from where they are, their phone or their company's HQ.
* fallback: only a default, such as New York for a +1 area code the table doesn't know, or a multi-zone country's default.
  It shows as "Time zone unknown" and never counts as in or out of their hours. It never blocks a call (Rakesh, 4 Nov).

Writes since 53.6 store ``timezone_source``. Older values are read by the same rule every time, with no backfill (Rakesh,
4 Nov): a rep's edit is verified, a stored default whose phone gives nothing better is fallback, anything else inferred.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import String, and_, case, func, literal, or_
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.prospects.timezone_data import NANP_DEFAULT
from gtm.modules.prospects.timezones import COUNTRY_DEFAULTS, phone_zone

PROVENANCE_KEY = "_provenance"  # prospects/service.py, which imports this module
VERIFIED, INFERRED, FALLBACK = "verified", "inferred", "fallback"
SOURCES = (VERIFIED, INFERRED, FALLBACK)
TRUSTED = (VERIFIED, INFERRED)


def _fallback_area_codes() -> frozenset[str]:
    """Every +1 area code that only gives the default: the same answer ``phone_zone`` gives, as a list SQL can use."""
    return frozenset(f"{code}" for code in range(200, 1000) if phone_zone(f"+1{code}5550147") == (NANP_DEFAULT, True))


FALLBACK_AREA_CODES = _fallback_area_codes()


def _digits(phone: str | None) -> str:
    return "".join(ch for ch in (phone or "") if ch.isdigit() or ch == "+")


def legacy_default(zone: str | None, phone: str | None) -> bool:
    """An older stored zone that is only the default for its phone."""
    digits = _digits(phone)
    if zone == NANP_DEFAULT and digits.startswith("+1") and len(digits) == 12:
        return digits[2:5] in FALLBACK_AREA_CODES
    return any(zone == default and digits.startswith(code) for code, default in COUNTRY_DEFAULTS.items())


def _manual(contact: Any) -> bool:
    data = contact.enrichment_data if isinstance(getattr(contact, "enrichment_data", None), dict) else {}
    marks = data.get(PROVENANCE_KEY) if isinstance(data.get(PROVENANCE_KEY), dict) else {}
    mark = marks.get("timezone") if isinstance(marks.get("timezone"), dict) else {}
    return mark.get("source") == "manual"


def source_of(contact: Any) -> str | None:
    """verified, inferred or fallback; None when there's no zone at all."""
    if not contact.timezone:
        return None
    if getattr(contact, "timezone_source", None) in SOURCES:
        return contact.timezone_source
    if _manual(contact):
        return VERIFIED
    return FALLBACK if legacy_default(contact.timezone, contact.phone) else INFERRED


def trusted_zone(contact: Any) -> str | None:
    """Their zone when it can be used for their hours, else None (unknown)."""
    return contact.timezone if source_of(contact) in TRUSTED else None


def source_sql(p: Any) -> ColumnElement:
    """``source_of`` as SQL, for filters and counts. ``p`` is the contacts table or ProspectRecord."""
    digits = func.regexp_replace(func.coalesce(p.phone, ""), r"[^0-9+]", "", "g")
    nanp = and_(p.timezone == NANP_DEFAULT, digits.op("~")(r"^\+1[0-9]{10}$"), func.substr(digits, 3, 3).in_(sorted(FALLBACK_AREA_CODES)))
    country = or_(*(and_(p.timezone == default, digits.startswith(code)) for code, default in COUNTRY_DEFAULTS.items()))
    manual = p.enrichment_data[PROVENANCE_KEY]["timezone"]["source"].astext == "manual"
    return case(
        (func.coalesce(p.timezone, "") == "", literal(None, String)),
        (p.timezone_source.in_(SOURCES), p.timezone_source),
        (manual, literal(VERIFIED)),
        (or_(nanp, country), literal(FALLBACK)),
        else_=literal(INFERRED),
    )


def unknown_sql(p: Any) -> ColumnElement[bool]:
    """No zone, or only a default: "Time zone unknown"."""
    return or_(func.coalesce(p.timezone, "") == "", source_sql(p) == FALLBACK)
