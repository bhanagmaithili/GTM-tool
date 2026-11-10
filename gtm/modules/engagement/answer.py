"""Does a client's email need an answer or an action from us? A small yes/no read, once per message, cached on the message.

"Waiting on us" (the Pipeline view, My day, the Day review and its email, the deal alerts) is set from what the client wrote: a
question, a request, something they ask of us needs an answer; "thanks", "looks good" with nothing needed does not (Leadoo, 9 Nov).
The first words of the fresh message (no quoted thread, no signature, no addresses) go to the small model, inside the workspace's AI
budget and its own daily cap, and each read is a row in AI usage. The answer is stored on the message (``activities.metadata`` under
``needs_answer``) and never asked again. When it can't run (no AI, the budget or the cap reached, a timeout, an error) nothing is
stored, and the engagement rule falls back to the plain-text reading in gtm.modules.engagement.asks.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timedelta
from typing import Any

import anthropic
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.engagement import asks
from gtm.platform import ai
from gtm.platform.config import get_settings

log = logging.getLogger(__name__)

FEATURE = "engagement.needs_answer"
KEY = "needs_answer"
VERSION = 1
DAILY_CAP = 300
CHARS = 700

SYSTEM = """You read one email a client or prospect sent to a sales team, and say whether it needs an answer or an action from the team. Say yes when they ask a question, request something, ask for a document, a call or a date, or expect the team to do something. Say no when nothing is needed from the team: a thank-you, "looks good", an acknowledgement, a calendar notice, an out-of-office, a signature. Judge only the words of the message itself, not what the conversation is about; a short thank-you or "looks good" needs nothing. If it is really unclear, say yes."""

_TOOL = {
    "name": "say_if_an_answer_is_needed",
    "description": "Whether the email needs an answer or action from our side.",
    "input_schema": {"type": "object", "properties": {"needs_answer": {"type": "boolean"}, "why": {"type": "string", "description": "At most 12 words."}}, "required": ["needs_answer"]},
}


async def _used_today(session: AsyncSession) -> int:
    return await session.scalar(select(func.count()).select_from(ai.AiCall).where(ai.AiCall.feature == FEATURE, ai.AiCall.created_at >= func.now() - timedelta(days=1))) or 0


async def read(session: AsyncSession, subject: str | None, body: str | None, *, user_id: uuid.UUID | None = None, wait: float = 20.0) -> bool | None:
    """True when the email needs an answer or action, False when it doesn't, None when it couldn't be read. Never raises."""
    if asks.is_notice(subject):
        return False  # a calendar's notice is answered in the calendar: no model needed
    text = asks.fresh_text(body)
    if not text:
        return None
    client = ai.claude_client()
    if client is None or await ai.workspace_blocked(session) or await _used_today(session) >= DAILY_CAP:
        return None
    model = get_settings().meddpicc_read_model
    started = time.monotonic()
    # Only what they wrote: the subject is not sent. A reply under "3 quick questions" made a bare thank-you read as a request (Leadoo, 10 Nov).
    content = f"The message:\n{text[:CHARS]}"
    try:
        reply = await asyncio.wait_for(
            client.messages.create(model=model, max_tokens=60, system=SYSTEM, tools=[_TOOL], tool_choice={"type": "tool", "name": _TOOL["name"]}, messages=[{"role": "user", "content": content}]),
            timeout=wait,
        )  # fmt: skip
    except TimeoutError:
        ai.log_call(session, user_id=user_id, feature=FEATURE, model=model, usage=None, latency_ms=int((time.monotonic() - started) * 1000), outcome="timeout")
        return None
    except (anthropic.APIError, ai.AiBudgetReached) as error:
        log.warning("needs-answer read failed: %s", error)
        ai.log_call(session, user_id=user_id, feature=FEATURE, model=model, usage=None, latency_ms=int((time.monotonic() - started) * 1000), outcome="error", error=str(error)[:500])
        return None
    ai.log_call(session, user_id=user_id, feature=FEATURE, model=model, usage=reply.usage, latency_ms=int((time.monotonic() - started) * 1000), outcome="ok")
    said = next((block.input for block in reply.content if getattr(block, "type", None) == "tool_use"), None)
    answer = said.get(KEY) if isinstance(said, dict) else None
    return answer if isinstance(answer, bool) else None


def stored(metadata: Any) -> bool | None:
    """What was already read for this message: True or False, or None when it has not been (or the stored value is not ours)."""
    found = metadata.get(KEY) if isinstance(metadata, dict) else None
    return found.get("answer") if isinstance(found, dict) and found.get("v") == VERSION and isinstance(found.get("answer"), bool) else None


def record(answer: bool, now: datetime) -> dict[str, Any]:
    return {KEY: {"v": VERSION, "answer": answer, "at": now.isoformat(timespec="seconds"), "model": get_settings().meddpicc_read_model}}
