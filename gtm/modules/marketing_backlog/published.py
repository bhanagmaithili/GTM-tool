"""Overlap with what is already published: a suggested topic whose words are the words of a live title is left out, so the agents suggest only non-overlapping topics. Plain word matching, no AI and no call: a title counts as covered when it
has the same words as a live one, when every word of the shorter title (four or more) is in the longer one, or when three quarters of their words are shared."""
from __future__ import annotations

import re
from typing import Iterable

_STOP = frozenset("a an the of to for in on and or with how what why when is are be your you our we it its at by from this that vs".split())
SHARED = 0.75
MIN_SUBSET = 4


def _words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (title or "").lower()) if w not in _STOP}


def overlaps(title: str, published: Iterable[str]) -> str | None:
    """The live title this one repeats, or None."""
    mine = _words(title)
    if not mine:
        return None
    for live in published:
        theirs = _words(live)
        if not theirs:
            continue
        small, big = (mine, theirs) if len(mine) <= len(theirs) else (theirs, mine)
        if mine == theirs or (len(small) >= MIN_SUBSET and small <= big) or len(mine & theirs) / len(mine | theirs) >= SHARED:
            return live
    return None
