"""Every prospect's phone numbers in international (E.164) form, only where the country is certain (Rakesh, 4 Nov: "Some numbers
are not showing country codes"; 5 Nov: "a lot of India numbers are also 10 digits … be careful in mapping these countries").

A number is put in E.164 as it's saved, the main one and the extra ones alike, by ``decide``:
- a country code counts only when it was typed, with + or 00. Leading digits are never read as one;
- without one, only a confirmed country: where the prospect is (prospecting's or an imported sheet's location), else the
  account's headquarters, read only when it names a country (or is a US "City, ST"). Never a time zone, never a region;
- even then, a number that could also be a mobile in another likely country (an Indian mobile is ten digits, like a US or
  Canadian number) is ambiguous, and so is one whose digits would have to lose a country code to fit;
- anything not clearly one country's is left exactly as typed. Nothing is guessed.
``gtm.tools.normalise_phones`` decides the same way for the numbers saved before, and lists every one for review.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

import phonenumbers
from sqlalchemy import column, event, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import attributes

from gtm.modules.calling.route import country_of_place
from gtm.modules.prospects.timezones import location_of

_companies = table("companies", column("id", UUID(as_uuid=True)), column("headquarters"))
# Where the team's prospects are, so a bare number that could be a mobile in another of them isn't put in either. A US number
# is also, digit for digit, a valid Indian landline; what goes wrong is an Indian mobile read as American, so it's mobiles
# elsewhere that make a number ambiguous.
LIKELY = ("US", "CA", "IN", "GB", "AU", "SG", "AE")
_MOBILE = (phonenumbers.PhoneNumberType.MOBILE, phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE)
Flag = Literal["would change", "already E.164", "ambiguous", "no country", "invalid", "empty"]
How = Literal["typed +code", "prospect country", "account HQ", ""]


@dataclass(frozen=True)
class Decision:
    proposed: str | None  # the E.164 form, only when it's certain
    country: str | None
    how: How
    flag: Flag


def _e164(parsed: phonenumbers.PhoneNumber) -> str:
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def _as_typed(text: str, region: str) -> tuple[phonenumbers.PhoneNumber | None, bool]:
    """The number read in this country with its digits exactly as typed (a national 0 allowed), and whether it fits only
    by losing leading digits as a country code, which is never done."""
    try:
        parsed = phonenumbers.parse(text, region)
    except phonenumbers.NumberParseException:
        return None, False
    if not phonenumbers.is_valid_number(parsed):
        return None, False
    digits, national = re.sub(r"\D", "", text), phonenumbers.national_significant_number(parsed)
    meta = phonenumbers.PhoneMetadata.metadata_for_region(region)
    if digits in (national, (getattr(meta, "national_prefix", None) or "") + national):
        return parsed, False
    return None, True


def decide(raw: str | None, prospect_place: str | None = None, hq_place: str | None = None) -> Decision:
    text = (raw or "").strip()
    if not text:
        return Decision(None, None, "", "empty")
    if text.startswith("00"):
        text = "+" + text[2:].lstrip()
    if text.startswith("+"):
        try:
            parsed = phonenumbers.parse(text, None)
        except phonenumbers.NumberParseException:
            return Decision(None, None, "typed +code", "invalid")
        if not phonenumbers.is_valid_number(parsed):
            return Decision(None, phonenumbers.region_code_for_number(parsed), "typed +code", "invalid")
        e164 = _e164(parsed)
        return Decision(e164, phonenumbers.region_code_for_number(parsed), "typed +code", "already E.164" if e164 == raw.strip() else "would change")
    for place, how in ((prospect_place, "prospect country"), (hq_place, "account HQ")):
        if region := country_of_place(place):
            break
    else:
        return Decision(None, None, "", "no country")
    parsed, code_inside = _as_typed(text, region)
    if parsed is None:
        return Decision(None, region, how, "ambiguous" if code_inside else "invalid")
    e164 = _e164(parsed)
    for other in LIKELY:
        if other != region and (elsewhere := _as_typed(text, other)[0]) is not None and _e164(elsewhere) != e164 and phonenumbers.number_type(elsewhere) in _MOBILE:
            return Decision(None, region, how, "ambiguous")
    return Decision(e164, region, how, "would change")


def to_e164(raw: str | None, prospect_place: str | None = None, hq_place: str | None = None) -> str | None:
    """The number in E.164, or None when it isn't certain."""
    return decide(raw, prospect_place, hq_place).proposed


def normalised(raw: str | None, prospect_place: str | None = None, hq_place: str | None = None) -> str | None:
    """E.164 when it's certain, else the number exactly as it was."""
    return to_e164(raw, prospect_place, hq_place) or raw


def normalised_extras(extras: Any, prospect_place: str | None = None, hq_place: str | None = None) -> Any:
    """The extra numbers ([{"number": ..., "label": ...}]) with each number in E.164 where it's certain."""
    if not isinstance(extras, list):
        return extras
    return [{**item, "number": normalised(item.get("number"), prospect_place, hq_place)} if isinstance(item, dict) and item.get("number") else item for item in extras]


def _changed(target: Any, name: str) -> bool:
    try:
        return attributes.get_history(target, name).has_changes()
    except Exception:
        return True


def _headquarters(connection: Any, company_id: Any) -> str | None:
    return connection.execute(select(_companies.c.headquarters).where(_companies.c.id == company_id)).scalar() if company_id else None


def _on_save(_mapper: Any, connection: Any, target: Any) -> None:
    wants_main, wants_extras = _changed(target, "phone") and getattr(target, "phone", None), _changed(target, "additional_phones") and getattr(target, "additional_phones", None)
    if not (wants_main or wants_extras):
        return
    places = (location_of(target), _headquarters(connection, getattr(target, "company_id", None)))
    if wants_main:
        target.phone = normalised(target.phone, *places)
    if wants_extras:
        target.additional_phones = normalised_extras(target.additional_phones, *places)


def listen(model: Any) -> None:
    """Put the model's numbers in E.164 whenever a row is added or its numbers change (both apps map ``contacts``)."""
    event.listen(model, "before_insert", _on_save)
    event.listen(model, "before_update", _on_save)
