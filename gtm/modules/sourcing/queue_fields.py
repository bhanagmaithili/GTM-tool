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
