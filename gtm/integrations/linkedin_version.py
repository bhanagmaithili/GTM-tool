"""The one LinkedIn-Version (YYYYMM) every LinkedIn client sends: ads, lead forms, company page and posts.

LinkedIn retires a version about a year after it comes out and answers 426 to a retired one. The default is the newest version LinkedIn lists as live (checked 19 Nov 2026: 202611).
An admin can type a newer one in the connection card's "API version" box (or the posts slot's setting) without a deploy; this module only holds the default and the two words around it.
"""
from __future__ import annotations

import re

DEFAULT = "202611"
_SHAPE = re.compile(r"\d{4}(0[1-9]|1[0-2])")


def valid(value: str) -> bool:
    return bool(_SHAPE.fullmatch(value))


def pick(given: str | None) -> str:
    """The version an admin typed when it has the YYYYMM shape, else the default."""
    given = (given or "").strip()
    return given if valid(given) else DEFAULT


def retired(version: str) -> str:
    return f"LinkedIn retired the API version the CRM sends ({version}); the CRM needs a newer one. An admin can type a newer API version on this connection (Settings, Integrations)."
