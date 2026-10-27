"""Shared Anthropic async client.

Older services instantiate their own ``anthropic.AsyncAnthropic`` — this
module gives Zippy a single, reusable client so we're not spinning up fresh
httpx pools for every agent call.
"""
from __future__ import annotations

import logging
from typing import Optional

import anthropic

from app.config import settings
from app.clients.ai_audit import audited_anthropic

logger = logging.getLogger(__name__)

_client: Optional[anthropic.AsyncAnthropic] = None

# Per-request timeout for Zippy's model calls. The SDK default is 10 minutes,
# which held a chat request (and an API worker) open long after the browser
# had given up; a ZIPPY_MAX_TOKENS reply on the standard model finishes well
# inside this.
ZIPPY_REQUEST_TIMEOUT_SECONDS = 120.0


def get_anthropic_client() -> Optional[anthropic.AsyncAnthropic]:
    """Return a cached async Anthropic client, or None if no key is set."""
    global _client
    api_key = settings.claude_api_key
    if not api_key:
        return None
    if _client is None:
        _client = audited_anthropic("zippy.classic", api_key=api_key, timeout=ZIPPY_REQUEST_TIMEOUT_SECONDS)
    return _client
