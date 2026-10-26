"""
Single-use values in Redis.

Two auth flows need "exactly once" across both API replicas, so the state
lives in Redis rather than process memory:

* the sign-in hand-off code (put_once / take_once): the Google callback
  stores the JWT under a short-lived code and the SPA swaps it exactly once;
* Google-connect OAuth states (claim_once): a state is burned on its first
  callback so a captured consent link can't be replayed.

Every helper raises OneTimeStoreUnavailable when Redis can't be reached;
callers fail closed (an auth step that can't be proven single-use is refused).
"""
from __future__ import annotations

from typing import Any, Optional

from redis.exceptions import RedisError

from app.config import settings


class OneTimeStoreUnavailable(RuntimeError):
    """Redis could not be reached, so single use cannot be guaranteed."""


# GET + DEL in one step: a value can be taken at most once even when two
# requests race for it.
_TAKE_SCRIPT = """
local value = redis.call('get', KEYS[1])
if value then
  redis.call('del', KEYS[1])
end
return value
"""


def _client() -> Any:
    from redis import asyncio as aioredis

    return aioredis.from_url(settings.REDIS_URL, decode_responses=True)


async def _close(client: Any) -> None:
    try:
        await client.aclose()
    except Exception:  # pragma: no cover - closing must never mask the result
        pass


async def put_once(key: str, value: str, ttl_seconds: int) -> None:
    """Store `value` under `key` for at most `ttl_seconds`."""
    client = _client()
    try:
        await client.set(key, value, ex=ttl_seconds)
    except (RedisError, OSError) as exc:
        raise OneTimeStoreUnavailable(str(exc)) from exc
    finally:
        await _close(client)


async def take_once(key: str) -> Optional[str]:
    """Return the value stored under `key` and delete it; None if absent/expired."""
    client = _client()
    try:
        return await client.eval(_TAKE_SCRIPT, 1, key)
    except (RedisError, OSError) as exc:
        raise OneTimeStoreUnavailable(str(exc)) from exc
    finally:
        await _close(client)


async def claim_once(key: str, ttl_seconds: int) -> bool:
    """True the first time `key` is claimed within `ttl_seconds`, False after."""
    client = _client()
    try:
        return bool(await client.set(key, "1", nx=True, ex=ttl_seconds))
    except (RedisError, OSError) as exc:
        raise OneTimeStoreUnavailable(str(exc)) from exc
    finally:
        await _close(client)
