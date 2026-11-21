"""Parts of the agent step that need no database: what Studio answered, read into drafts and research notes.

Moved out of agent.py (it was at the 400-line limit). ``agent.MAX_DRAFTS`` and ``agent.drafts_in`` still work: agent.py imports them from here. No imports of sibling modules, so any module can import this at the top.
"""
from __future__ import annotations

import json
from typing import Any

MAX_DRAFTS = 5


def drafts_in(output: Any) -> tuple[list[dict[str, str]], str | None]:
    """The drafts (up to 5) and the research notes in what Studio answered; tolerant of the answer being plain text or a list."""
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except ValueError:
            output = {"body": output}
    if not isinstance(output, dict):
        return [], None
    raw = output.get("drafts") if isinstance(output.get("drafts"), list) else [output] if (output.get("body") or output.get("draft")) else []
    found = []
    for item in raw[:MAX_DRAFTS]:
        item = item if isinstance(item, dict) else {"body": str(item)}
        body = str(item.get("body") or item.get("draft") or item.get("text") or "").strip()
        if body:
            found.append({"title": str(item.get("title") or "").strip()[:300], "body": body, "check": json.dumps(item["check"] if "check" in item else item.get("checks"), default=str) if (item.get("check") or item.get("checks")) else ""})
    notes = output.get("research_notes") or output.get("notes") or output.get("brief")
    return found, (str(notes).strip() if notes else None)
