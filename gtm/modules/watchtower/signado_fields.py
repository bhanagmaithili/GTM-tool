"""Reading a Signado lead whatever shape it comes in (spec 14.4). Signado publishes no payload format, so this is generous.

The names come from its Warm Leads table: contact, current role, source (Posted, Commented or Reacted, with the keyword, creator or competitor),
AI score, why they fit, post text, company fit, full location and last engaged. Nested shapes like ``lead.person.name``, ``company.domain`` and
``post.url`` are read too. When the first real delivery shows the shape, an alias added here and a replay put it right.
"""
from __future__ import annotations

import re
from typing import Any

# A nested object under one of these keys is read with its key as a prefix. A container's fields are read on their own too:
# a company's name must never pass for the person's.
_NESTS = ("lead", "person", "contact", "profile", "company", "organization", "post", "source", "engagement", "author", "post_author", "signal")
_CONTAINERS = ("lead", "signal", "engagement", "source")
_ALIASES: dict[str, tuple[str, ...]] = {
    "id": ("id", "lead_id", "lead_uuid", "event_id", "signal_id"),
    "person": ("person_name", "person_full_name", "contact_name", "contact_full_name", "profile_name", "lead_name", "full_name", "name", "person", "contact"),
    "person_url": ("person_linkedin_url", "person_profile_url", "person_url", "contact_linkedin_url", "contact_profile_url", "profile_linkedin_url", "profile_url", "linkedin_url", "linkedin"),
    "title": ("person_current_role", "person_title", "person_job_title", "person_position", "person_headline", "contact_title", "current_role", "job_title", "title", "position", "role", "headline"),
    "company": ("company_name", "organization_name", "person_company", "contact_company", "current_company", "company", "organization", "organisation"),
    "domain": ("company_domain", "company_website", "organization_domain", "domain", "website", "company_url"),
    "company_page": ("company_linkedin_url", "company_page", "organization_linkedin_url"),
    "engagement": ("engagement_type", "engagement_action", "source_action", "source_type", "engagement", "interaction", "action", "activity", "type"),
    "monitor": ("source_keyword", "source_name", "source_value", "keyword", "competitor", "creator", "monitor", "monitored_source", "source"),
    "monitor_type": ("monitor_type", "source_kind", "source_category"),
    "text": ("post_text", "post_content", "post_body", "post_snippet", "snippet", "comment_text", "text", "content", "comment"),
    "post_url": ("post_url", "post_link", "post_linkedin_url", "source_url", "url", "link"),
    "comment_url": ("comment_url", "comment_link", "engagement_url"),
    "date": ("last_engaged", "last_engaged_at", "engaged_at", "post_date", "occurred_at", "date", "created_at", "timestamp"),
    "ai_score": ("ai_score", "lead_score", "fit_score", "ai_fit_score", "score"),
    "fit_reason": ("why_they_fit", "why_fit", "fit_reason", "ai_reason", "reason", "why"),
    "company_fit": ("company_fit", "company_fit_score", "icp_fit"),
    "location": ("full_location", "person_location", "location", "city"),
    "author": ("post_author_name", "author_name", "post_author", "author"),
    "author_url": ("post_author_url", "post_author_linkedin_url", "author_linkedin_url", "author_url", "author_profile_url"),
    "author_company": ("post_author_company", "author_company", "author_company_name"),
    "author_company_page": ("post_author_company_url", "author_company_linkedin_url", "author_company_page"),
}  # fmt: skip
# What's kept on the signal beyond its own columns.
EXTRA = ("ai_score", "fit_reason", "company_fit", "location", "comment_url", "author", "author_url", "author_company", "author_company_page", "company_page")


def _snake(key: str) -> str:
    out = "".join(f"_{char.lower()}" if char.isupper() else char for char in key).lstrip("_")
    return out.replace("-", "_").replace(" ", "_").lower()


def flat(lead: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Every value at its own name and, inside a known nest, at ``nest_name`` too. What's at the top wins over the same name inside."""
    found: dict[str, Any] = {}
    nested: dict[str, Any] = {}
    for raw_key, value in lead.items():
        key = _snake(str(raw_key))
        if isinstance(value, dict):
            inner = flat(value, f"{key}_" if key in _NESTS else prefix)
            for name, item in inner.items():
                nested.setdefault(name, item)
                if key in _CONTAINERS:
                    nested.setdefault(name.removeprefix(f"{key}_"), item)
            continue
        found[f"{prefix}{key}"] = value
    return {**nested, **found}


def _scalar(value: Any) -> Any:
    if isinstance(value, list):
        value = next((item for item in value if item not in (None, "")), None)
    return value if not isinstance(value, (dict, list)) else None


def read_lead(lead: dict[str, Any]) -> dict[str, Any]:
    fields = flat(lead)
    return {field: next((_scalar(fields[name]) for name in names if _scalar(fields.get(name)) not in (None, "")), None) for field, names in _ALIASES.items()}


def mapped(fields: dict[str, Any]) -> bool:
    """Something to file it under: a person or a company. Anything else is counted, never stored as an empty row."""
    return any(fields.get(key) for key in ("person", "person_url", "company", "domain"))


def extra_of(fields: dict[str, Any]) -> dict[str, Any] | None:
    kept = {key: fields[key] for key in EXTRA if fields.get(key) not in (None, "")}
    return {key: (str(value)[:2000] if isinstance(value, str) else value) for key, value in kept.items()} or None


_ACTION = re.compile(r"^\s*(posted|commented|reacted|liked)\b\s*(on|to)?\s*[·:|\-–—]*\s*", re.IGNORECASE)


def monitor_of(value: str | None) -> str | None:
    """Signado's Source column puts the action first ("Commented · Rocketlane"). The monitor is what's after it."""
    if not value:
        return value
    return _ACTION.sub("", value).strip() or value
