"""Single-run locks for Celery tasks, backed by Redis.

Beat re-enqueues most jobs on a fixed tick while one run can legitimately take
longer than the tick (inbox backfills, report sends behind a queue backlog).
Two overlapping runs then race the same cursor or "already sent" marker and
produce duplicate activities or duplicate emails. Wrap the task body in
``single_run_lock`` and skip the run when another one holds the lock.

The lock value is a per-run token and release is compare-and-delete, so a run
whose lock already expired can never delete the lock a newer run now holds.
"""
from __future__ import annotations

import logging
import uuid
from contextlib import contextmanager
from typing import Iterator, Optional

import redis

from app.config import settings

logger = logging.getLogger(__name__)

_RELEASE_IF_OWNER = """
if redis.call('get', KEYS[1]) == ARGV[1] then
  return redis.call('del', KEYS[1])
end
return 0
"""


@contextmanager
def single_run_lock(
    name: str,
    ttl_seconds: int,
    *,
    client: Optional[redis.Redis] = None,
) -> Iterator[bool]:
    """Yield True when this run may proceed, False when another run holds ``name``.

    Pick ``ttl_seconds`` above the task's hard time limit so a killed worker's
    lock always expires before the next legitimate run. If Redis itself is
    unreachable the broker is down too, so the run proceeds unlocked rather
    than adding a new failure mode.
    """
    r = client or redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    key = f"lock:{name}"
    token = uuid.uuid4().hex
    try:
        acquired = bool(r.set(key, token, nx=True, ex=ttl_seconds))
    except redis.RedisError:
        acquired = None

    if acquired is None:
        logger.warning("Lock %s unavailable; running unlocked", name)
        yield True
        return

    if not acquired:
        logger.info("Lock %s is held by another run; skipping", name)
        yield False
        return

    try:
        yield True
    finally:
        try:
            r.eval(_RELEASE_IF_OWNER, 1, key, token)
        except redis.RedisError:
            pass  # the TTL expires it
