"""How two companies are recognised as one: their root domain, or their name without punctuation and legal suffixes."""
from __future__ import annotations

import re

_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*://")
_PUNCTUATION = re.compile(r"[^\w\s]+", re.UNICODE)
# The second-to-last labels of two-part public suffixes (acme.co.uk, acme.com.au, acme.co.in).
_SECOND_LEVEL = frozenset({"co", "com", "org", "net", "ac", "gov", "edu"})
_NAME_SUFFIXES = frozenset({"inc", "ltd", "llc", "gmbh", "pvt", "plc", "corp", "technologies", "software", "systems", "labs", "ai", "hq"})
_REAL_DOMAIN = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
# Placeholder domains a CRM account may carry (acme.unknown): they name no real company.
_PLACEHOLDER_TLDS = frozenset({"unknown", "local", "invalid", "test", "example", "internal", "none", "null", "localhost"})
# Shorter than this, "one name contains the other" is coincidence, not a duplicate.
NEAR_MATCH_MIN = 4


def root_domain(value: object) -> str:
    """The registrable domain of a URL or host: lower-case, with no scheme, path, www. or subdomains. "" when it isn't one."""
    host = _SCHEME.sub("", str(value or "").strip().lower()).split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].split(":", 1)[0].strip(". ")
    parts = [part for part in host.split(".") if part]
    if len(parts) > 2 and parts[-2] in _SECOND_LEVEL and len(parts[-1]) == 2:
        host = ".".join(parts[-3:])
    elif len(parts) > 2:
        host = ".".join(parts[-2:])
    else:
        host = ".".join(parts)
    return host if _REAL_DOMAIN.fullmatch(host) and host.rsplit(".", 1)[-1] not in _PLACEHOLDER_TLDS else ""


def domain_label(domain: str) -> str:
    """The name part of a root domain: "hrone" for both hrone.cloud and hrone.co.uk."""
    parts = domain.split(".")
    if len(parts) >= 3 and parts[-2] in _SECOND_LEVEL and len(parts[-1]) == 2:
        return parts[-3]
    return parts[0] if parts else ""


def normalize_name(value: object) -> str:
    """Lower-case, no punctuation, no legal or generic suffixes. A name that's only suffixes ("Labs AI") stays as it is."""
    words = _PUNCTUATION.sub(" ", str(value or "").lower()).split()
    trimmed = list(words)
    while trimmed and trimmed[-1] in _NAME_SUFFIXES:
        trimmed.pop()
    return " ".join(trimmed or words)


def deal_company_name(deal_name: object) -> str:
    """A deal's company, from names like "Acme - Beacon"."""
    return normalize_name(str(deal_name or "").split(" - ", 1)[0])


def near_match(one: str, other: str) -> bool:
    """One normalized name contains the other, and the shorter is long enough to mean it."""
    if not one or not other or one == other:
        return False
    shorter, longer = sorted((one, other), key=len)
    return len(shorter) >= NEAR_MATCH_MIN and shorter in longer
