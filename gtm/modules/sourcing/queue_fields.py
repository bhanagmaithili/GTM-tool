"""Reading fields out of research objects, whose shape Studio decides."""
from __future__ import annotations

from typing import Any


def text_list(value: Any) -> list[str]:
    """Personas and signals as display strings: Studio sends plain strings or small objects."""
    if not isinstance(value, list):
        return []
    found = []
    for item in value:
        if isinstance(item, dict):
            parts = [item.get(key) for key in ("title", "name", "label", "detail", "url")]
            text = " · ".join(str(part) for part in parts if part)
        else:
            text = str(item) if item is not None else ""
        if text.strip():
            found.append(text.strip())
    return found


def latest_signals(research: Any) -> list[str]:
    """What's going on at the account: section 19's positive signals, or an older result's key signals."""
    research = research if isinstance(research, dict) else {}
    positive = research.get("positive_signals")
    found: list[str] = []
    for items in positive.values() if isinstance(positive, dict) else []:
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict) and item.get("detail"):
                found.append(" · ".join(str(part) for part in (item["detail"], item.get("source_url")) if part))
            elif isinstance(item, str) and item:
                found.append(item)
    found = found or text_list(research.get("key_signals"))
    # An account found from LinkedIn posts says who did what (spec 47.4).
    return [f"Why now: {research['why_now']}", *found] if research.get("signal_ids") and research.get("why_now") else found
