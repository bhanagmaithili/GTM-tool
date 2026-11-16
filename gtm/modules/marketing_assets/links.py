"""Tracked links (M2 phase 2): an asset's address with its utm_source, utm_medium, utm_campaign and utm_content, stable and safe to build twice."""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from gtm.modules.marketing_assets.models import AssetRecord

# What each kind is tracked as when the asset has not set its own: (utm_source, utm_medium).
DEFAULTS: dict[str, tuple[str, str]] = {
    "post": ("linkedin", "social"),
    "article": ("blog", "organic"),
    "newsletter": ("newsletter", "email"),
    "community_card": ("community", "community"),
    "share_kit": ("share", "employee"),
    "page": ("website", "organic"),
    "ad": ("ads", "paid"),
    "video": ("youtube", "video"),
    "other": ("other", "other"),
}
KEYS = ("utm_source", "utm_medium", "utm_campaign", "utm_content")
AUTHOR_SEP = "-by-"


def slug(value: str | None) -> str:
    """Lower-case letters, numbers and hyphens: what intake keeps for utm_source, medium and campaign, applied to content too so a link reads the same every time."""
    out, last = [], "-"
    for ch in " ".join((value or "").split()).lower():
        ch = ch if ch.isascii() and ch.isalnum() else "-"
        if ch != "-" or last != "-":
            out.append(ch)
        last = ch
    return "".join(out).strip("-")[:120]


def defaults_for(asset: AssetRecord) -> dict[str, str]:
    """The four values the asset's tracked link carries: its own where set, else the kind's, else made from its key and campaign."""
    source, medium = DEFAULTS.get(asset.kind, (slug(asset.kind) or "marketing", "other"))
    content = asset.utm_content or asset.asset_key
    if not asset.utm_content and asset.kind == "share_kit" and asset.author_name and slug(asset.author_name):
        content = f"{asset.asset_key}{AUTHOR_SEP}{slug(asset.author_name)}"
    values = {
        "utm_source": asset.utm_source or source,
        "utm_medium": asset.utm_medium or medium,
        "utm_campaign": asset.utm_campaign or asset.campaign or asset.program or asset.asset_key,
        "utm_content": content,
    }
    return {key: slug(value) for key, value in values.items()}


def add_params(url: str, values: dict[str, str]) -> str:
    """url with the utm values set; other query parameters and the fragment stay, and doing it twice changes nothing."""
    parts = urlsplit(url.strip())
    kept = [(name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True) if name.lower() not in values]
    return urlunsplit(parts._replace(query=urlencode(kept + list(values.items()), safe="/:@,")))


def tracked_link(asset: AssetRecord) -> tuple[str | None, dict[str, str]]:
    """(the link, its values); the link is None while the asset has no http(s) address yet."""
    values = defaults_for(asset)
    url = (asset.url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return None, values
    return add_params(url, values), values
