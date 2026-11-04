"""Which tool dials a number (spec 54.1, 54.3).

The country comes from the number's own country code, else where the prospect is, else the account's headquarters. Still
unknown, the rep picks: nothing is guessed. The admin's rules go first match wins, then the default. With the override on, a
rep's own choice for a country comes before the rules. Aircall needs a connection and the rep's Aircall user and number:
without them the call goes by Phone, and the rep is told why.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import phonenumbers

from gtm.modules.calling.vocabulary import AIRCALL, PHONE, TOOL_LABELS

# Names a location or headquarters line may give, for the countries the team calls most. Anything else is asked about.
_NAMES = {
    "united states": "US", "usa": "US", "u.s.": "US", "america": "US", "india": "IN", "united kingdom": "GB", "uk": "GB", "england": "GB",
    "scotland": "GB", "great britain": "GB", "ireland": "IE", "germany": "DE", "france": "FR", "netherlands": "NL", "spain": "ES", "italy": "IT",
    "sweden": "SE", "denmark": "DK", "norway": "NO", "finland": "FI", "switzerland": "CH", "austria": "AT", "belgium": "BE", "poland": "PL",
    "portugal": "PT", "canada": "CA", "mexico": "MX", "brazil": "BR", "australia": "AU", "new zealand": "NZ", "singapore": "SG", "japan": "JP",
    "israel": "IL", "united arab emirates": "AE", "uae": "AE", "dubai": "AE", "saudi arabia": "SA", "south africa": "ZA",
}  # fmt: skip
# A US state or city line ("Austin, TX") reads as the US.
_US_STATE = re.compile(r",\s*[A-Z]{2}\s*$")


def country_of_number(phone: str | None) -> str | None:
    """Only a number written with its country code says where it is."""
    if not phone or not phone.strip().startswith("+"):
        return None
    try:
        parsed = phonenumbers.parse(phone.strip(), None)
    except phonenumbers.NumberParseException:
        return None
    return phonenumbers.region_code_for_number(parsed) or None


def country_of_place(place: str | None) -> str | None:
    text = (place or "").strip()
    if not text:
        return None
    lowered = text.lower()
    for part in reversed([piece.strip() for piece in lowered.split(",")]):
        if part in _NAMES:
            return _NAMES[part]
    if _US_STATE.search(text):
        return "US"
    return next((code for name, code in _NAMES.items() if len(name) > 3 and re.search(rf"\b{re.escape(name)}\b", lowered)), None)


def country_of(phone: str | None, *places: str | None) -> str | None:
    return country_of_number(phone) or next((found for place in places if (found := country_of_place(place))), None)


@dataclass(frozen=True)
class Route:
    tool: str | None
    country: str | None
    why: str
    fallback: str | None = None

    @property
    def label(self) -> str | None:
        return TOOL_LABELS.get(self.tool or "")


def by_rules(rules: list[Any], default_tool: str, country: str) -> str:
    for rule in rules if isinstance(rules, list) else []:
        if isinstance(rule, dict) and country in (rule.get("countries") or []):
            return str(rule.get("tool"))
    return default_tool


def pick(*, country: str | None, rules: list[Any], default_tool: str, tools_on: dict[str, Any], override_allowed: bool, preferences: dict[str, Any], aircall_ready: str | None, chosen: str | None = None) -> Route:
    """``aircall_ready``: None when Aircall can dial for this rep, else why not. ``chosen``: the rep's pick for this one call."""
    if chosen and override_allowed:
        tool, why = chosen, "You chose it for this call."
    elif country is None:
        return Route(tool=None, country=None, why="We can't tell which country this number is in. Pick the tool for this call.")
    elif override_allowed and preferences.get(country) in (PHONE, AIRCALL):
        tool, why = str(preferences[country]), f"Your own choice for {country}."
    else:
        tool = by_rules(rules, default_tool, country)
        why = f"The calling rules send {country} numbers to {TOOL_LABELS.get(tool, tool)}."
    if tool == AIRCALL and (tools_on.get(AIRCALL) is False or aircall_ready):
        reason = "Aircall is switched off" if tools_on.get(AIRCALL) is False else aircall_ready
        return Route(tool=PHONE, country=country, why=why, fallback=f"{reason}, so this call goes by Phone.")
    return Route(tool=tool if tool in (PHONE, AIRCALL) else PHONE, country=country, why=why)
