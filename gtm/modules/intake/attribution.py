"""Where a lead came from, as campaign, asset and UTM fields: tidied, never rejected."""
from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlsplit

CLICK_IDS = ("gclid", "gbraid", "wbraid", "li_fat_id", "rdt_cid", "fbclid", "fbc")  # Google, LinkedIn, Reddit and Meta click IDs; case matters, so they are kept as sent (the OpenAI one is added when its name is confirmed)
ATTRIBUTION_KEYS = ("campaign", "asset", "utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", *CLICK_IDS, "landing_page_url", "referrer_url")
LIMIT = 200
URL_LIMIT = 2000
LOWER = frozenset({"utm_source", "utm_medium", "utm_campaign"})
FROM_URL = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", *CLICK_IDS)


def _tidy(key: str, value: Any) -> str:
    """One value: trimmed, whitespace collapsed, cut to its limit, lower-cased where grouping needs it. Empty string when nothing is left."""
    if value is None or isinstance(value, (dict, list, tuple, set, bytes)):
        return ""
    try:
        text = " ".join(str(value).split())[: URL_LIMIT if key in ("landing_page_url", "referrer_url") else LIMIT]
    except Exception:
        return ""
    return text.lower() if key in LOWER else text


def normalise(data: Any) -> dict[str, str]:
    """The attribution keys found in data (a dict, or anything with the keys as attributes), tidied and without empties. Never raises."""
    try:
        source = data if isinstance(data, dict) else {key: getattr(data, key, None) for key in ATTRIBUTION_KEYS}
        found = {key: text for key in ATTRIBUTION_KEYS if (text := _tidy(key, source.get(key)))}
        url = found.get("landing_page_url")
        if url and any(key not in found for key in FROM_URL):
            try:
                pairs = parse_qsl(urlsplit(url).query, keep_blank_values=False)
            except ValueError:  # a malformed address keeps its text and fills nothing
                pairs = []
            for name, value in pairs:
                name = name.strip().lower()
                if name in FROM_URL and name not in found and (text := _tidy(name, value)):
                    found[name] = text
        return found
    except Exception:
        return {}


def merge(first: dict[str, str], defaults: dict[str, str]) -> dict[str, str]:
    """first, with any key it lacks taken from defaults."""
    return {**{k: v for k, v in defaults.items() if v}, **{k: v for k, v in first.items() if v}}
