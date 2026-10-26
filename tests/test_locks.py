"""single_run_lock: one run at a time, and a run never releases a lock it no
longer owns.

Pure-logic tests: an in-memory stand-in replaces Redis.
"""
from __future__ import annotations

import redis

from app.core.locks import single_run_lock


class FakeRedis:
    def __init__(self, fail: bool = False):
        self.store: dict[str, str] = {}
        self.fail = fail

    def set(self, key, value, nx=False, ex=None):
        if self.fail:
            raise redis.ConnectionError("down")
        if nx and key in self.store:
            return None
        self.store[key] = value
        return True

    def eval(self, script, numkeys, key, token):
        if self.store.get(key) == token:
            del self.store[key]
            return 1
        return 0


def test_first_run_gets_the_lock_and_releases_it():
    r = FakeRedis()
    with single_run_lock("job", 60, client=r) as acquired:
        assert acquired is True
        assert "lock:job" in r.store
    assert "lock:job" not in r.store


def test_overlapping_run_is_told_to_skip():
    r = FakeRedis()
    with single_run_lock("job", 60, client=r) as first:
        with single_run_lock("job", 60, client=r) as second:
            assert first is True
            assert second is False
        # The skipped run must not have released the holder's lock.
        assert "lock:job" in r.store


def test_lock_released_even_when_the_body_raises():
    r = FakeRedis()
    try:
        with single_run_lock("job", 60, client=r):
            raise RuntimeError("task failed")
    except RuntimeError:
        pass
    assert "lock:job" not in r.store


def test_expired_run_does_not_delete_a_newer_runs_lock():
    r = FakeRedis()
    with single_run_lock("job", 60, client=r):
        # Simulate the TTL expiring and another run taking the lock.
        r.store["lock:job"] = "someone-else"
    assert r.store["lock:job"] == "someone-else"


def test_runs_unlocked_when_redis_is_unreachable():
    with single_run_lock("job", 60, client=FakeRedis(fail=True)) as acquired:
        assert acquired is True
