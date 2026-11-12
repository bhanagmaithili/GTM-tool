"""Which Watchtower a rep is running, from what it calls itself: watchtower/0.3.3 (spec 40.7)."""
from __future__ import annotations

import re

_NUMBER = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def number_of(client: str | None) -> str | None:
    found = _NUMBER.search(client or "")
    return found[0] if found else None


def _parts(text: str | None) -> tuple[int, ...] | None:
    found = _NUMBER.search(text or "")
    return tuple(int(part) for part in found.groups()) if found else None


READ_ONLY_MIN = "0.3.9"  # Watchtower reads the rep's own screen from here on; it no longer sends (Rakesh, 5 Nov).
HEARD_WITHIN = 3  # days: past that, a rep's Watchtower isn't counted as running


def running_read_only(seen_at, client: str | None, now) -> bool:
    """Their Watchtower is 0.3.9 or later and was heard from in the last 3 days, so it confirms steps itself."""
    from datetime import timedelta

    return seen_at is not None and now - seen_at <= timedelta(days=HEARD_WITHIN) and number_of(client) is not None and not older_than(client, READ_ONLY_MIN)


def older_than(client: str | None, floor: str) -> bool:
    """It said what it is, and that's before this version."""
    mine, least = _parts(client), _parts(floor)
    return mine is not None and least is not None and mine < least


def may_send(client: str | None, minimum: str) -> bool:
    """A client that can't say what it is gets nothing, as it could be one of the old ones."""
    return number_of(client) is not None and not older_than(client, minimum)


def reads_only(client: str | None) -> bool:
    """It said what it is, and it is 0.3.9 or later: it reads the rep's screen and never sends."""
    return number_of(client) is not None and not older_than(client, READ_ONLY_MIN)
