"""Every prospect's phone numbers in international (E.164) form (Rakesh, 4 Nov: "Some numbers are not showing country codes").

A number is put in E.164 as it's saved, the main one and the extra ones alike: from its own country code when it has one
(+ or 00), else from the country where the prospect is or the account's headquarters (the calling rules' own reading,
gtm.modules.calling.route). A number that doesn't say its country and has nowhere to read one from, or isn't a real number
for that country, is saved as it was typed: nothing is guessed. ``gtm.tools.normalise_phones`` does the same to the numbers
saved before this.
"""
from __future__ import annotations

from typing import Any

import phonenumbers
from sqlalchemy import column, event, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import attributes

from gtm.modules.calling.route import country_of_place
from gtm.modules.prospects.timezones import location_of

_companies = table("companies", column("id", UUID(as_uuid=True)), column("headquarters"))


def to_e164(raw: str | None, *places: str | None) -> str | None:
    """The number in E.164, or None when it can't be told for sure."""
    text = (raw or "").strip()
    if not text:
        return None
    if text.startswith("00"):
        text = "+" + text[2:]
    region = None if text.startswith("+") else next((found for place in places if (found := country_of_place(place))), None)
    if not text.startswith("+") and region is None:
        return None
    try:
        parsed = phonenumbers.parse(text, region)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(parsed):
        return None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def normalised(raw: str | None, *places: str | None) -> str | None:
    """E.164 when it can be told, else the number as it was."""
    return to_e164(raw, *places) or raw


def normalised_extras(extras: Any, *places: str | None) -> Any:
    """The extra numbers ([{"number": ..., "label": ...}]) with each number in E.164 where it can be told."""
    if not isinstance(extras, list):
        return extras
    return [{**item, "number": normalised(item.get("number"), *places)} if isinstance(item, dict) and item.get("number") else item for item in extras]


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
