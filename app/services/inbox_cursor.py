"""Cursor rules shared by the shared-inbox and personal-inbox syncs.

Both syncs read Gmail in time windows and keep a cursor ("everything received
before this epoch has been handled"). Two rules keep that promise honest:

* A message that failed holds the cursor just before it, so the next run reads
  it again instead of the cursor sailing past it (the old behaviour silently
  lost such messages).
* A message that keeps failing is let go after MAX_MESSAGE_ATTEMPTS runs and
  reported, so one poison message can never wedge an inbox — the failure mode
  that per-message isolation was introduced to fix in the first place.
"""
from __future__ import annotations

import logging
from typing import Optional

import redis

logger = logging.getLogger(__name__)

MAX_MESSAGE_ATTEMPTS = 5
MESSAGE_FAILURE_TTL_SECONDS = 7 * 86400


def next_cursor(*, window_end: int, last_epoch: int, held_failures: list[Optional[int]]) -> int:
    """Where a sync cursor may move after a pass over a window.

    ``held_failures`` holds the Gmail receive time (epoch seconds) of each
    message that failed and is still being retried, or None when it could not
    even be fetched (date unknown) — then the cursor stays at ``last_epoch``.
    """
    cursor = window_end
    for internal_date in held_failures:
        if internal_date:
            cursor = min(cursor, internal_date - 1)
        else:
            cursor = min(cursor, last_epoch)
    return max(cursor, 0)


class MessageFailureTracker:
    """Per-message failed-attempt counters in Redis (best-effort)."""

    def __init__(self, client, key_prefix: str) -> None:
        self._r = client
        self._prefix = key_prefix

    def _key(self, gmail_id: str) -> str:
        return f"{self._prefix}:{gmail_id}"

    def record(self, gmail_id: str) -> int:
        """Count one more failed attempt; returns the running total."""
        try:
            attempts = int(self._r.incr(self._key(gmail_id)))
            self._r.expire(self._key(gmail_id), MESSAGE_FAILURE_TTL_SECONDS)
            return attempts
        except redis.RedisError:
            return 1

    def clear(self, gmail_id: str) -> None:
        try:
            self._r.delete(self._key(gmail_id))
        except redis.RedisError:
            pass

    def triage(self, failures: list[tuple[str, Optional[int]]]) -> tuple[list[Optional[int]], list[str]]:
        """Split this run's failures into (dates that hold the cursor, ids given up on)."""
        held: list[Optional[int]] = []
        given_up: list[str] = []
        for gmail_id, internal_date in failures:
            if self.record(gmail_id) >= MAX_MESSAGE_ATTEMPTS:
                given_up.append(gmail_id)
            else:
                held.append(internal_date)
        if given_up:
            logger.error(
                "Inbox sync (%s): giving up on %d message(s) after %d attempts: %s",
                self._prefix, len(given_up), MAX_MESSAGE_ATTEMPTS, ", ".join(given_up[:5]),
            )
        return held, given_up
