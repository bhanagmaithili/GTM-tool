"""Refused on save: a LinkedIn API version that is not YYYYMM (shared by the LinkedIn ads, lead forms and page cards)."""
from __future__ import annotations

from gtm.integrations import linkedin_version
from gtm.integrations.brevo import ToolError


def check_version(values: dict[str, str]) -> None:
    given = (values.get("api_version") or "").strip()
    if given and not linkedin_version.valid(given):
        raise ToolError("The LinkedIn API version is six digits, year then month, for example 202611.")
