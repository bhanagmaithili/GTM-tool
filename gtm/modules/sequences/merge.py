"""Merge fields ({{first_name}} and friends): filled per person, and never sent with one left blank."""
from __future__ import annotations

import re
from typing import Any

from gtm.modules.sequences.vocabulary import MERGE_FIELDS

FIELD = re.compile(r"\{\{\s*([a-zA-Z_]+)\s*\}\}")


def fields_in(*texts: str | None) -> set[str]:
    return {match.group(1).lower() for text in texts if text for match in FIELD.finditer(text)}


def unknown_fields(*texts: str | None) -> list[str]:
    return sorted(fields_in(*texts) - set(MERGE_FIELDS))


def render(text: str | None, values: dict[str, Any]) -> tuple[str, list[str]]:
    """The text with every field filled, and the fields it couldn't fill (blank or unknown)."""
    missing: list[str] = []

    def fill(match: re.Match[str]) -> str:
        key = match.group(1).lower()
        value = str(values.get(key) or "").strip()
        if not value:
            missing.append(key)
            return match.group(0)
        return value

    return FIELD.sub(fill, text or ""), sorted(set(missing))


def values_for(*, first_name: str | None, last_name: str | None, title: str | None, company: str | None, sender_name: str | None) -> dict[str, str]:
    sender = (sender_name or "").strip()
    return {
        "first_name": (first_name or "").strip(),
        "last_name": (last_name or "").strip(),
        "title": (title or "").strip(),
        "company": (company or "").strip(),
        "sender_name": sender,
        "sender_first_name": sender.split(" ")[0] if sender else "",
    }


def label(field: str) -> str:
    return MERGE_FIELDS.get(field, field.replace("_", " "))
