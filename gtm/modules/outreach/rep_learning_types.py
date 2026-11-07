"""One plain rule worked out for a rep, with how many messages are behind it."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Learned:
    key: str
    text: str
    evidence: int
