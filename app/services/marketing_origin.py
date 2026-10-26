"""Helpers for Marketing Inbound leads.

A lead's ``marketing_channel`` is stored like a deal's ``marketing_source``:
a known channel key ("google_ads"), "events:<event name>", or "other:<text>".
"""
from __future__ import annotations

from typing import Optional, Sequence

# Mirrors MARKETING_LEAD_SOURCES in frontend/src/lib/dealSources.ts.
MARKETING_CHANNEL_LABELS = {
    "google_ads": "Google Ads",
    "meta_ads": "Meta Ads",
    "reddit_ads": "Reddit Ads",
    "chatgpt_ads": "ChatGPT Ads",
    "twitter_ads": "Twitter Ads",
    "bing_ads": "Bing Ads",
    "quora_ads": "Quora Ads",
    "g2_ads": "G2 Ads",
    "linkedin_ads": "LinkedIn Ads",
    "other": "Other",
    "events": "Events",
}
_KNOWN_MARKETING_SOURCES = set(MARKETING_CHANNEL_LABELS)
_LABEL_TO_KEY = {label.lower(): key for key, label in MARKETING_CHANNEL_LABELS.items()}


def channel_label(value: Optional[str]) -> str:
    """Human label for a stored channel ("events:CS Summit" -> "Events — CS Summit")."""
    text = (value or "").strip()
    if not text:
        return "Unspecified"
    if text.startswith("events:"):
        name = text[len("events:"):].strip()
        return f"Events — {name}" if name else "Events"
    if text.startswith("other:"):
        return text[len("other:"):].strip() or "Other"
    return MARKETING_CHANNEL_LABELS.get(text, text)


def normalize_channel(text: Optional[str], event_names: Sequence[str] = ()) -> Optional[str]:
    """Turn free text (an upload cell) into a stored channel value.

    Already-serialized values pass through; a known channel name or label maps
    to its key; a name from the event list becomes "events:<name>"; anything
    else is kept as "other:<text>".
    """
    raw = " ".join((text or "").split())
    if not raw:
        return None
    if raw.startswith(("events:", "other:")):
        return raw
    key = raw.lower().replace(" ", "_")
    if key in _KNOWN_MARKETING_SOURCES:
        return key if key not in ("events", "other") else key
    if raw.lower() in _LABEL_TO_KEY:
        return _LABEL_TO_KEY[raw.lower()]
    for name in event_names:
        if name.lower() == raw.lower():
            return f"events:{name}"
    return f"other:{raw}"


def deal_marketing_source(channel: Optional[str], events: Optional[Sequence[str]] = None) -> str:
    """Deal.marketing_source value for a marketing lead's channel.

    Serialized channels pass straight across; plain legacy text is mapped like
    normalize_channel, with event-like words becoming "events:<first tag>".
    """
    text = (channel or "").strip()
    if text.startswith(("events:", "other:")):
        return text
    key = text.lower().replace(" ", "_")
    if key in _KNOWN_MARKETING_SOURCES and key not in ("other", "events"):
        return key
    event_name = (events[0] if events else "") or ""
    if key == "events" or "event" in key or "summit" in key or "round_table" in key:
        return f"events:{event_name}"
    return f"other:{text}" if text else "other:Marketing"
