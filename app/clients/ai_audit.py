"""Every Claude call the classic app makes, logged in ``ai_calls`` with its cost (Settings → AI usage).

Use ``audited_anthropic(feature, ...)`` wherever a client is built. Each call is
tagged with the feature (or the one set with ``ai_feature`` around it) and, in
a signed-in request, the person (``ai_user``, set by the app's middleware).
Logging never gets in the way of the call: any failure here is swallowed.
"""
from __future__ import annotations

import logging
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from types import SimpleNamespace
from typing import Any, Iterator

import anthropic
from sqlalchemy import text

from app.database import task_session
from gtm.platform.ai import cost, refuse_over_budget

logger = logging.getLogger(__name__)

ai_feature: ContextVar[str | None] = ContextVar("ai_feature", default=None)
ai_user: ContextVar[uuid.UUID | None] = ContextVar("ai_user", default=None)

_INSERT = text(
    "INSERT INTO ai_calls (user_id, feature, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cost_usd, outcome) "
    "VALUES (:user_id, :feature, :model, :input, :output, :read, :write, :cost, :outcome)"
)


@contextmanager
def feature(name: str) -> Iterator[None]:
    """Tag the Claude calls made inside this block, e.g. ``with feature("accounts.research"):``."""
    token = ai_feature.set(name)
    try:
        yield
    finally:
        ai_feature.reset(token)


async def record(feature_name: str, model: str, usage: Any) -> None:
    try:
        tokens = SimpleNamespace(**{key: value or 0 for key, value in dict(usage or {}).items() if isinstance(value, int | float | None)})
        row = {
            "user_id": ai_user.get(), "feature": feature_name[:40], "model": (model or "unknown")[:64],
            "input": getattr(tokens, "input_tokens", 0), "output": getattr(tokens, "output_tokens", 0),
            "read": getattr(tokens, "cache_read_input_tokens", 0), "write": getattr(tokens, "cache_creation_input_tokens", 0),
            "cost": cost(model or "", tokens), "outcome": "end_turn",
        }  # fmt: skip
        async with task_session() as session:
            await session.execute(_INSERT, row)
            await session.commit()
    except Exception:  # noqa: BLE001 - the audit must never break the feature
        logger.debug("AI usage not logged", exc_info=True)


def audited_anthropic(default_feature: str, *, transport: Any = None, **kwargs: Any) -> anthropic.AsyncAnthropic:
    """An Anthropic client whose every non-streamed Messages call is logged with tokens and cost (``transport``: tests)."""

    async def log(response: Any) -> None:
        try:
            request = response.request
            if request.method != "POST" or not request.url.path.endswith("/messages") or response.status_code != 200:
                return
            if "json" not in response.headers.get("content-type", ""):
                return  # streamed answers are logged by their caller, never consumed here
            await response.aread()
            data = response.json()
            await record(ai_feature.get() or default_feature, data.get("model") or "", data.get("usage"))
        except Exception:  # noqa: BLE001
            logger.debug("AI usage not logged", exc_info=True)

    http = anthropic.DefaultAsyncHttpxClient(event_hooks={"request": [refuse_over_budget], "response": [log]}, **({"transport": transport} if transport else {}))
    return anthropic.AsyncAnthropic(http_client=http, **kwargs)
