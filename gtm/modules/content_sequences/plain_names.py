"""Names as Studio should read them: the plan's channel names carry counts and notes ('Pillar pages (5)', 'Comparison pages (5 new)') and a piece title carries its date ('Pillar pages (2026-11-18)').

Sent as they are, '(5)' reads as a request for five pages. This drops any trailing parenthetical, the same loose rule the plan matching uses (content_sequence_templates.plan_match), and keeps the original when nothing would be left.
"""
from __future__ import annotations

import re

_TRAILING = re.compile(r"\s*\([^()]*\)\s*$")


def plain(text: str | None) -> str | None:
    if text is None:
        return None
    value = text.strip()
    while (stripped := _TRAILING.sub("", value)) != value:
        value = stripped
    return value or text
