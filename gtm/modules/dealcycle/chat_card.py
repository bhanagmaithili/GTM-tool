"""The meeting highlights as a chat post (spec 33.2). The agent writes plain lines, worded differently each time, so this only gives them shape.

The meeting on its own line under a bold title, everyone joining as a bullet with their LinkedIn behind a link, a bold label on each
section, signals as bullets, and a blank line between sections. The words stay the agent's, and they're made safe here because the
result carries markup: what the agent wrote can't ping anyone or disguise a link.
"""
from __future__ import annotations

import re

from gtm.modules.notifications.render import chat_safe

_SEPARATOR = " | "
_WEB = re.compile(r"^https?://[^\s<>|]+$")
_LABELLED = re.compile(r"^([A-Z][^:|]{0,38}):\s+(.+)$")
_WHEN = re.compile(r"\d")


def _safe(text: str) -> str:
    return chat_safe(text.replace("**", "").strip())


def _heading(line: str) -> list[str]:
    title, _, when = line.rpartition(_SEPARATOR)
    return [f"*{_safe(title)}*", _safe(when)] if _WHEN.search(when) else [f"*{_safe(line)}*"]


def _person(line: str) -> str | None:
    """ "Name, title | LinkedIn | why they matter", which is how the agent lists who's coming."""
    parts = [part.strip() for part in line.split(_SEPARATOR)]
    link = next((part for part in parts if _WEB.match(part)), None)
    if link is None:
        return None
    rest = [part for part in parts if part != link and part]
    if not rest:
        return None
    who, *why = rest
    named = f"<{link}|{'LinkedIn' if 'linkedin.' in link.lower() else 'Link'}>"
    return f"• *{_safe(who)}* ({named})" + (f": {_safe(' '.join(why))}" if why else "")


def _section(line: str) -> str:
    found = _LABELLED.match(line)
    if found is None:
        return _safe(line)
    label, said = found.group(1).strip(), found.group(2)
    points = [point for point in said.split("; ") if point.strip()]
    if "signal" in label.lower() and len(points) > 1:
        return "\n".join([f"*{_safe(label)}*", *(f"• {_safe(point)}" for point in points)])
    return f"*{_safe(label)}:* {_safe(said)}"


def for_chat(highlights: str) -> str:
    lines = [line.strip() for line in highlights.splitlines() if line.strip()]
    blocks: list[str] = []
    joining: list[str] = []

    def close_joining() -> None:
        if joining:
            blocks.append("\n".join(["*Who's joining*", *joining]))
            joining.clear()

    for index, line in enumerate(lines):
        if index == 0 and _SEPARATOR in line:
            blocks.append("\n".join(_heading(line)))
            continue
        person = _person(line) if _SEPARATOR in line else None
        if person:
            joining.append(person)
            continue
        close_joining()
        blocks.append(_section(line))
    close_joining()
    return "\n\n".join(blocks)
