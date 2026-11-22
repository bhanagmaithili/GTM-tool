"""What Studio posts back when a run ends (spec 29.2), from a workflow's last step or a ``runAgent`` callback.

A result can arrive twice, and that changes nothing. It can also arrive after the CRM gave up waiting, and it's still taken in.
"""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration import unknown_domains
from gtm.modules.notifications import events as notification_events
from gtm.modules.sourcing import ingest, runs, runs_marketing as marketing_runs
from gtm.modules.sourcing.answers import answer_in
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.errors import NotFound, Unprocessable

_FAILED = frozenset({"failed", "failure", "error", "errored", "cancelled"})
_PARTIAL = frozenset({"partial"})
_TAKES_LATE = ("no_result", "failed_to_start")
INGEST_ERROR = "ingest_error"
logger = logging.getLogger(__name__)


@dataclass
class Incoming:
    run_id: uuid.UUID
    status: str
    answer: Any
    error: str | None
    usage: dict[str, Any] | None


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
    return Incoming(run_id=run_id, status=status, answer=answer_in(body), error=error, usage=usage)


def studio_words(incoming: Incoming, body: dict[str, Any]) -> str | None:
    """Studio's own reason for a failed or partial answer, from the envelope's ``errors[]`` (read from the body, else from the answer inside it, which may be double-encoded). None when there are no errors[] or the answer carries its own ``error``: the plain text stays."""
    if incoming.error or incoming.status not in ("failed", "partial"):
        return None
    from gtm.modules.content_sequences import v2_results  # noqa: PLC0415 - kept out of module load

    for found in ({**body, "contract_version": body.get("contract_version") or "1.0"}, incoming.answer):  # a callback with errors[] but no workflow name is read as an envelope too
        env = v2_results.unwrap(found)
        if env is not None and env.errors:
            env = v2_results.Envelope(**{**env.__dict__, "status": incoming.status if incoming.status == "partial" else "failed", "usage": env.usage or incoming.usage or {}})
            return v2_results.failure_reason(env)
    return None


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
    if run.status not in (*ACTIVE_RUN_STATES, *_TAKES_LATE) and not (run.counts or {}).get(INGEST_ERROR):
        # It's already ended with a result. A second, different one doesn't overwrite what reps may already be working from.
        return {"ok": True, "ignored": True}
    # A domain look-up answers with a list of companies. Everything else answers with one object.
    output = ingest.parse_output(incoming.answer, many=unknown_domains.is_lookup(run))
    try:
        # A savepoint: whatever the ingest half-did is undone if it raises, so a replay starts clean.
        async with session.begin_nested():
            await _take_in(session, run, incoming, output, body, digest, now)
    except Exception as problem:  # noqa: BLE001 - the result must never be lost to a bug in taking it in
        logger.exception("Studio result for run %s could not be taken in", incoming.run_id)
        await _keep_raw(session, incoming.run_id, body, problem, now)
        await session.commit()
        return {"ok": True, "stored": True, "taken_in": False}
    await session.commit()
    return {"ok": True}


async def _take_in(session: AsyncSession, run: StudioRunRecord, incoming: Incoming, output: dict[str, Any] | None, body: dict[str, Any], digest: str, now: datetime) -> None:
    gave_up = run.ended_at if marketing_runs.reopen_late(run, incoming.status if output is not None else "failed") else None  # a late success after the sweeper: the draft is kept, and shown as late
    run.output, run.output_hash = body, digest
    run.usage = (output or {}).get("usage") if isinstance((output or {}).get("usage"), dict) else incoming.usage
    run.next_attempt_at = None
    words = studio_words(incoming, body)  # Studio's own errors[] (a fail-fast input check says no model call was made)
    if incoming.status == "failed":
        await runs.finish(session, run, status="failed", output=output, error=incoming.error or words or "Studio marked the run failed.", now=now, partial=True)
    elif output is None:
        await runs.finish(session, run, status="failed", output=None, error=words or "Studio finished, but its output couldn't be read.", now=now)
    else:
        await runs.finish(session, run, status="succeeded", output=output, error=incoming.error or words, now=now, partial=incoming.status == "partial")
    if gave_up is not None:
        await marketing_runs.note_late(session, run, gave_up, now)
    if run.counts and run.counts.get(INGEST_ERROR):
        run.counts = {key: value for key, value in run.counts.items() if key != INGEST_ERROR}


async def _keep_raw(session: AsyncSession, run_id: uuid.UUID, body: dict[str, Any], problem: Exception, now: datetime) -> None:
    """Studio's answer is kept whole on the run, which is marked failed with the reason, and a re-post or a replay takes it in again."""
    run = await session.scalar(select(StudioRunRecord).where(StudioRunRecord.id == run_id).execution_options(populate_existing=True))
    if run is None:
        return
    reason = f"The CRM couldn't take Studio's result in ({type(problem).__name__}: {str(problem)[:200]}). The raw result is kept on this run."
    run.output, run.output_hash = body, None
    run.counts = {**(run.counts or {}), INGEST_ERROR: reason}
    run.status, run.ended_at, run.error, run.next_attempt_at = "failed", now, reason, None
    try:
        async with session.begin_nested():
            await notification_events.run_finished(session, run, failed=True, now=now)
    except Exception:  # noqa: BLE001
        logger.exception("The note about run %s's lost result could not be sent", run_id)


async def replay(session: AsyncSession, run_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    """Take in the result kept by ``_keep_raw`` (after the cause is fixed). Does nothing for a run that has none."""
    run = await session.get(StudioRunRecord, run_id)
    if run is None or not (run.counts or {}).get(INGEST_ERROR) or not isinstance(run.output, dict):
        return {"ok": False, "replayed": False}
    return await receive(session, run.output, now)
