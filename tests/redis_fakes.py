"""In-memory stand-in for the async Redis client used by app.core.one_time.

Shared by the sign-in hand-off and Google-connect state tests. Not a test
module (no test_ prefix), so pytest never collects it.
"""
from __future__ import annotations

import redis


class FakeAsyncRedis:
    def __init__(self, fail: bool = False):
        self.store: dict[str, str] = {}
        self.ttl: dict[str, int] = {}
        self.fail = fail

    def _check(self) -> None:
        if self.fail:
            raise redis.ConnectionError("down")

    async def set(self, key, value, ex=None, nx=False):
        self._check()
        if nx and key in self.store:
            return None
        self.store[key] = value
        self.ttl[key] = ex
        return True

    async def eval(self, script, numkeys, key):
        # Only the take-once script is used: GET then DEL, atomically.
        self._check()
        return self.store.pop(key, None)

    async def aclose(self):
        return None
