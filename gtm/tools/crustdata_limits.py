"""What lets the backfill's tracks run side by side without overspending or tripping Crustdata's limits.

``Buckets``: one sliding-window token bucket per endpoint (each endpoint has its own requests-a-minute limit on the account: 5, 15 or 30 on self-serve tiers) plus one global cap (default 200 a minute).
Their limits are read from the account's own ``/account/endpoints`` at the start and adjusted from the ``X-RateLimit-Limit`` header of every answer; an answer that says no request is left makes the endpoint wait
the ``X-RateLimit-Reset`` seconds. ``Ledger``: ONE credit ceiling for every track: a batch reserves its worst case before it is sent and settles to what was really charged, and a refusal for credits anywhere
halts every track.
"""
from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

DEFAULT_RPM = 10  # an endpoint the account didn't list: slow rather than sorry
GLOBAL_RPM = 200
WINDOW = 60.0


class Buckets:
    def __init__(self, limits: dict[str, int] | None = None, *, default: int = DEFAULT_RPM, global_rpm: int = GLOBAL_RPM, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self.limits, self.default, self.global_rpm, self._clock, self._sleep = dict(limits or {}), default, global_rpm, clock, sleep
        self._used: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._lock = asyncio.Lock()
        self._until: dict[str, float] = {}  # an endpoint told to wait: not before this time

    @classmethod
    def from_endpoints(cls, body: Any, **kw: Any) -> Buckets:
        """From the answer of /account/endpoints: each listed endpoint's effective_rate_limit_rpm."""
        found: dict[str, int] = {}
        for entry in (body.get("endpoints") if isinstance(body, dict) else None) or []:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str) and isinstance(entry.get("effective_rate_limit_rpm"), int) and entry["effective_rate_limit_rpm"] > 0 and entry.get("status") == "enabled":
                found[entry["path"]] = entry["effective_rate_limit_rpm"]
        return cls(found, **kw)

    def _trim(self, queue: deque[float], now: float) -> None:
        while queue and now - queue[0] >= WINDOW:
            queue.popleft()

    async def acquire(self, path: str) -> None:
        """Wait until this endpoint and the account as a whole both have room for one more request in the last minute."""
        while True:
            async with self._lock:
                now = self._clock()
                used = self._used.setdefault(path, deque())
                self._trim(used, now)
                self._trim(self._all, now)
                wait = max(0.0, self._until.get(path, 0.0) - now)
                if len(used) >= self.limits.get(path, self.default):
                    wait = max(wait, WINDOW - (now - used[0]))
                if len(self._all) >= self.global_rpm:
                    wait = max(wait, WINDOW - (now - self._all[0]))
                if wait <= 0:
                    used.append(now)
                    self._all.append(now)
                    return
            await self._sleep(wait)

    def observe(self, path: str, headers: httpx.Headers) -> None:
        """Adapt to what an answer says: the limit it reports, and a wait when nothing is left."""
        try:
            if (limit := headers.get("x-ratelimit-limit")) is not None and int(float(limit)) > 0:
                self.limits[path] = int(float(limit))
            if (left := headers.get("x-ratelimit-remaining")) is not None and int(float(left)) <= 0:
                self._until[path] = self._clock() + min(float(headers.get("x-ratelimit-reset") or 1.0), WINDOW)
        except ValueError:
            return


class Ledger:
    """The one credit ceiling every track draws on. Single event loop, so the methods need no lock."""

    def __init__(self, ceiling: float) -> None:
        self.ceiling, self.spent, self.reserved = float(ceiling), 0.0, 0.0
        self.halted: str | None = None
        self.start_balance: float | None = None  # the live balance first seen: what every track has really spent is this minus the balance now

    def reserve(self, worst: float) -> str | None:
        """None when the batch may go (its worst case is set aside), else why not."""
        if self.halted:
            return self.halted
        if self.spent + self.reserved + worst > self.ceiling:
            return f"the shared ceiling would be passed: {self.spent:g} spent + {self.reserved:g} held by other batches + {worst:g} worst case > {self.ceiling:g}"
        self.reserved += worst
        return None

    def settle(self, worst: float, actual: float) -> None:
        self.reserved = max(0.0, self.reserved - worst)
        self.spent += actual

    def observe_balance(self, balance: float | None) -> None:
        """Take the real figure: the live balance falls by whatever any track was charged, so ``spent`` never lags behind it (a call whose answer didn't say its price, or tracks running side by side)."""
        if balance is None:
            return
        if self.start_balance is None:
            self.start_balance = balance + self.spent
        self.spent = max(self.spent, self.start_balance - balance)

    def halt(self, why: str) -> None:
        """A refusal for credits (402) anywhere stops every track at its next batch."""
        self.halted = self.halted or why
