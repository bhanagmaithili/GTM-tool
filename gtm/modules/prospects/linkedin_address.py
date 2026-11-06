"""A person's public LinkedIn address, as the CRM keeps it: https://www.linkedin.com/in/<slug>/ (Rakesh, 6 Nov 2026).

Watchtower's matching and Open link both read this one value, so only a person's own public profile is accepted: not a Sales Navigator page, a company, a
search, the messaging screen or LinkedIn's internal member id. Whatever is accepted is stored the same way (https, no query, one trailing slash).
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from gtm.platform.errors import Unprocessable

# What a first path segment other than "in" is, in words a rep understands.
_NOT_A_PERSON = {
    "sales": "That's a Sales Navigator address.",
    "company": "That's a company page.",
    "school": "That's a school page.",
    "search": "That's a LinkedIn search.",
    "messaging": "That's the messaging screen.",
    "feed": "That's a post or the LinkedIn feed.",
    "jobs": "That's a jobs page.",
    "groups": "That's a group page.",
}
_MEMBER_ID = re.compile(r"^AC[A-Za-z]{2}[A-Za-z0-9_-]{16,}$")
_SLUG = re.compile(r"^[^/?#\s]+$")


def public_profile(raw: str | None) -> str:
    """The canonical address for what a rep pasted, or why it can't be one."""
    value = (raw or "").strip()
    if not value:
        raise Unprocessable("Paste their LinkedIn address.")
    parts = urlsplit(value if "://" in value else f"https://{value}")
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not (host == "linkedin.com" or host.endswith(".linkedin.com")):
        raise Unprocessable("That isn't a LinkedIn address.")
    segments = [segment for segment in parts.path.split("/") if segment]
    first = segments[0].lower() if segments else ""
    if first != "in" or len(segments) < 2:
        said = _NOT_A_PERSON.get(first, "That isn't a person's profile.")
        raise Unprocessable(f"{said} Open their profile on LinkedIn and paste the address from the browser, which looks like linkedin.com/in/their-name.")
    slug = segments[1]
    if not _SLUG.match(slug) or _MEMBER_ID.match(slug):
        raise Unprocessable("That's LinkedIn's internal id, not their public address. Open their profile and paste linkedin.com/in/their-name.")
    return f"https://www.linkedin.com/in/{slug.lower()}/"
