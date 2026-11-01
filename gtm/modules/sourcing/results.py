"""What Studio posts back when a run ends (spec 29.2), from a workflow's last step or a ``runAgent`` callback.

A result can arrive twice, and that changes nothing. It can also arrive after the CRM gave up waiting, and it's still taken in.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing import ingest, runs
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.errors import NotFound, Unprocessable

_FAILED = frozenset({"failed", "failure", "error", "errored", "cancelled"})
_PARTIAL = frozenset({"partial"})
# Where a runAgent callback may hold the agent's answer. Studio sends agent_response. The raw payload's kept too.
_AGENT_ANSWER = "agent_response"
_ANSWER_KEYS = ("output", _AGENT_ANSWER, "result", "response", "answer", "message", "content", "text")
_TAKES_LATE = ("no_result", "failed_to_start")


@dataclass
class Incoming:
    run_id: uuid.UUID
    status: str
    answer: Any
    error: str | None
    usage: dict[str, Any] | None


def _agents_words(value: Any) -> Any:
    """An agent's answer is its text, or an object or content blocks holding the text. Studio's is {files, result, sessionId}. Anything else is the answer itself."""
    if isinstance(value, list):
        texts = [item["text"] for item in value if isinstance(item, dict) and isinstance(item.get("text"), str)]
        return "\n".join(texts) if texts else value
    if isinstance(value, dict):
        for key in ("result", "output", "response", "answer", "message", "content", "text"):
            if isinstance(value.get(key), (str, list, dict)) and value[key]:
                return _agents_words(value[key])
    return value


def _answer_in(body: dict[str, Any]) -> Any:
    for place in (body, body.get("data") if isinstance(body.get("data"), dict) else {}):
        for key in _ANSWER_KEYS:
            if place.get(key) not in (None, ""):
                return _agents_words(place[key]) if key == _AGENT_ANSWER else place[key]
    return None


def read_body(body: dict[str, Any]) -> Incoming:
    """A workflow's ``{workflow, crm_run_id, status, output, error}``, or an agent's callback with the ID in ``requestMetadata``."""
    request_metadata = body.get("requestMetadata") if isinstance(body.get("requestMetadata"), dict) else {}
    metadata = request_metadata.get("metadata") if isinstance(request_metadata.get("metadata"), dict) else body.get("metadata") if isinstance(body.get("metadata"), dict) else {}
    try:
        run_id = uuid.UUID(str(body.get("crm_run_id") or metadata.get("crm_run_id") or ""))
    except ValueError:
        raise Unprocessable("This result has no crm_run_id.") from None
    said = str(body.get("status") or "").strip().lower()
    error = str(body["error"]) if body.get("error") else None
    status = "failed" if said in _FAILED or (not said and error) else "partial" if said in _PARTIAL else "succeeded"
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else None
    return Incoming(run_id=run_id, status=status, answer=_answer_in(body), error=error, usage=usage)


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


async def receive(session: AsyncSession, body: dict[str, Any], now: datetime) -> dict[str, Any]:
    incoming = read_body(body)
    run = await session.scalar(select(StudioRunRecord).where(StudioRunRecord.id == incoming.run_id).with_for_update().execution_options(populate_existing=True))
    if run is None:
        raise NotFound("No run with that crm_run_id.")
    digest = _digest(incoming.answer)
    if run.output_hash == digest:
        return {"ok": True, "duplicate": True}
    if run.status not in (*ACTIVE_RUN_STATES, *_TAKES_LATE):
        # It's already ended with a result. A second, different one doesn't overwrite what reps may already be working from.
        return {"ok": True, "ignored": True}
    output = ingest.parse_output(incoming.answer)
    run.output, run.output_hash = body, digest
    run.usage = (output or {}).get("usage") if isinstance((output or {}).get("usage"), dict) else incoming.usage
    run.next_attempt_at = None
    if incoming.status == "failed":
        await runs.finish(session, run, status="failed", output=output, error=incoming.error or "Studio marked the run failed.", now=now, partial=True)
    elif output is None:
        await runs.finish(session, run, status="failed", output=None, error="Studio finished, but its output couldn't be read.", now=now)
    else:
        await runs.finish(session, run, status="succeeded", output=output, error=incoming.error, now=now, partial=incoming.status == "partial")
    await session.commit()
    return {"ok": True}
