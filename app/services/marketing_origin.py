"""Helpers for Marketing Inbound leads.

A lead's ``marketing_channel`` is stored like a deal's ``marketing_source``:
a channel key ("google_ads", "podcast"), "events:<event name>", or
"other:<text>". The channel LIST is editable (workspace settings); keys never
change, only labels, so renaming a channel needs no record updates.
"""
from __future__ import annotations

import re
from typing import Mapping, Optional, Sequence

# Built-in channels, in dropdown order. "events" and "other" are fixed: they
# drive the event dropdown / free-text description and can't be edited.
DEFAULT_CHANNELS = [
    {"value": "google_ads", "label": "Google Ads"},
    {"value": "meta_ads", "label": "Meta Ads"},
    {"value": "reddit_ads", "label": "Reddit Ads"},
    {"value": "chatgpt_ads", "label": "ChatGPT Ads"},
    {"value": "twitter_ads", "label": "Twitter Ads"},
    {"value": "bing_ads", "label": "Bing Ads"},
    {"value": "quora_ads", "label": "Quora Ads"},
    {"value": "g2_ads", "label": "G2 Ads"},
    {"value": "linkedin_ads", "label": "LinkedIn Ads"},
    {"value": "community", "label": "Community"},
    {"value": "other", "label": "Other"},
    {"value": "events", "label": "Events"},
]
FIXED_CHANNEL_KEYS = ("other", "events")
MAX_CHANNEL_LABEL_LEN = 80

# Back-compat names used by older call sites / tests.
MARKETING_CHANNEL_LABELS = {c["value"]: c["label"] for c in DEFAULT_CHANNELS}


def label_map(options: Optional[Sequence[Mapping]] = None) -> dict[str, str]:
    """key -> label for every channel (hidden ones keep their last label)."""
    labels = dict(MARKETING_CHANNEL_LABELS)
    for opt in options or []:
        if opt.get("value") and opt.get("label"):
            labels[str(opt["value"])] = str(opt["label"])
    return labels


def _title(key: str) -> str:
    return key.replace("_", " ").strip().title() or key


def channel_label(value: Optional[str], labels: Optional[Mapping[str, str]] = None) -> str:
    """Human label for a stored channel ("events:CS Summit" -> "Events — CS Summit")."""
    labels = labels or MARKETING_CHANNEL_LABELS
    text = (value or "").strip()
    if not text:
        return "Unspecified"
    if text.startswith("events:"):
        name = text[len("events:"):].strip()
        return f"Events — {name}" if name else "Events"
    if text.startswith("other:"):
        return text[len("other:"):].strip() or "Other"
    if ":" in text:
        # "<channel key>:<option>", e.g. "linkedin_ads:Q4 Lead Gen"
        key, _, item = text.partition(":")
        name = labels.get(key) or _title(key)
        item = item.strip()
        return f"{name} — {item}" if item else name
    return labels.get(text) or _title(text)


def make_channel_key(label: str, taken: set[str]) -> str:
    """Stable key for a new channel: a slug of its name, made unique."""
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:40] or "channel"
    if base in ("other", "events"):
        base = f"{base}_channel"
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


def normalize_channel(
    text: Optional[str],
    event_names: Sequence[str] = (),
    labels: Optional[Mapping[str, str]] = None,
) -> Optional[str]:
    """Turn free text (an upload cell) into a stored channel value.

    Already-serialized values pass through; a channel key or label maps to its
    key; a name from the event list becomes "events:<name>"; anything else is
    kept as "other:<text>".
    """
    labels = labels or MARKETING_CHANNEL_LABELS
    raw = " ".join((text or "").split())
    if not raw:
        return None
    if raw.startswith(("events:", "other:")):
        return raw
    if ":" in raw and raw.partition(":")[0] in labels:
        return raw  # already "<channel key>:<option>"
    if raw in labels:
        return raw
    lowered = raw.lower()
    for key, label in labels.items():
        if lowered == label.lower() or lowered.replace(" ", "_") == key:
            return key
    for name in event_names:
        if name.lower() == lowered:
            return f"events:{name}"
    return f"other:{raw}"


def deal_marketing_source(
    channel: Optional[str],
    events: Optional[Sequence[str]] = None,
    labels: Optional[Mapping[str, str]] = None,
) -> str:
    """Deal.marketing_source value for a marketing lead's channel.

    Serialized channels and known channel keys pass straight across; plain
    legacy text is mapped like normalize_channel, with event-like words
    becoming "events:<first tag>".
    """
    labels = labels or MARKETING_CHANNEL_LABELS
    text = (channel or "").strip()
    if text.startswith(("events:", "other:")):
        return text
    if ":" in text and text.partition(":")[0] in labels:
        return text  # "<channel key>:<option>" passes straight across
    key = text.lower().replace(" ", "_")
    if key in labels and key not in ("other", "events"):
        return key
    event_name = (events[0] if events else "") or ""
    if key == "events" or "event" in key or "summit" in key or "round_table" in key:
        return f"events:{event_name}"
    return f"other:{text}" if text else "other:Marketing"


def is_complete_channel(value: Optional[str], options: Optional[Sequence[Mapping]] = None) -> bool:
    """Is a new marketing lead's channel filled in enough?

    It needs its option too ("events:<event>", "other:<text>", "<channel key>:<option>")
    — EXCEPT a channel that has no options defined yet: picking the channel alone is
    enough there (Events and Other always need their second choice).
    """
    text = (value or "").strip()
    if not text:
        return False
    key, _, item = text.partition(":")
    key, item = key.strip(), item.strip()
    if not key:
        return False
    if item:
        return True
    if ":" in text or options is None or key in FIXED_CHANNEL_KEYS:
        return False
    entry = next((o for o in options if o.get("value") == key), None)
    return entry is not None and not (entry.get("items") or [])


async def current_channel_options(session) -> list[dict]:
    """Saved channel list including hidden entries (None -> defaults)."""
    from app.services.permissions import get_workspace_settings_row

    row = await get_workspace_settings_row(session)
    if row.channel_options is None:
        return [dict(c) for c in DEFAULT_CHANNELS]
    return [dict(c) for c in row.channel_options if isinstance(c, dict) and c.get("value")]


async def current_channel_labels(session) -> dict[str, str]:
    return label_map(await current_channel_options(session))
