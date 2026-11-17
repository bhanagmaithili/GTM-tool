"""The publish step, the Studio side (P2): the two calls to the Studio Publisher (stage `publish`, stage `status`) as runs of the sealed slot marketing.content_publish, what Studio is sent, and what its answer does.

- A call is a queued `StudioRunRecord` of the slot (run_type `content_publish`); the sourcing dispatcher sends it to the slot's webhook (an admin pastes it; the slot is seeded OFF, so with it OFF nothing is ever queued or sent).
- The answer comes back only through the shared POST /api/v1/studio/results (bearer token) carrying the run's `crm_run_id` and, as top-level keys, `{piece_id, idempotency_key, stage, status, staging_url, live_url, framer_item_id, error}`.
  `finish` takes it in once: it reads the posted body kept on the run and gives it to `publish_flow.apply_result` (idempotent; an old key, a repeat or an answer after live changes nothing).
- The CRM holds no Framer key and never goes live by itself: a team member deploys in Framer, the status call sees it live, and `apply_result` then runs Mark as posted.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.content import publish
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.errors import Conflict
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
SLOT = publish.SLOT
RUN_TYPE = "content_publish"


def _queue(session: AsyncSession, slot: StudioJobSlotRecord, piece: Piece, stage: str, key: str | None, now: datetime) -> StudioRunRecord:
    studio = StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, queued_at=now, counts={}, skipped=[],
        request={"run_type": RUN_TYPE, "stage": stage, "piece_id": str(piece.id), "idempotency_key": key},
    )  # fmt: skip
    session.add(studio)
    return studio


async def _slot(session: AsyncSession) -> StudioJobSlotRecord:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if slot is None or not slot.ready:
        raise Conflict("The website step isn't turned on yet.")  # nothing is queued while the slot is OFF
    return slot


async def _piece_of(session: AsyncSession, payload: dict[str, Any]) -> Piece:
    piece = await session.get(Piece, uuid.UUID(str(payload["piece_id"])))
    if piece is None:
        raise Conflict("That piece has gone.")
    return piece


async def start(session: AsyncSession, payload: dict[str, Any]) -> None:
    """The `publish` call (the start): queue one run of the slot for this attempt's key. Raises while the slot is OFF; `publish_flow.begin` keeps a failure here on the piece as 'failed'."""
    slot = await _slot(session)
    _queue(session, slot, await _piece_of(session, payload), "publish", payload.get("idempotency_key"), utc_now_naive())


async def _asking(session: AsyncSession, piece: Piece) -> bool:
    """A status call for this piece is already queued or running: asking again before it answers would only pile calls up."""
    rows = await session.scalars(select(StudioRunRecord.request).where(StudioRunRecord.job_slot == SLOT, StudioRunRecord.status.in_(ACTIVE_RUN_STATES)))
    return any((request or {}).get("piece_id") == str(piece.id) and (request or {}).get("stage") == "status" for request in rows)


async def ask(session: AsyncSession, payload: dict[str, Any]) -> dict[str, Any] | None:
    """The `status` call (is it live yet?): queue one run; the answer arrives later on the shared results route, so this returns None (nothing is applied here)."""
    slot = await _slot(session)
    piece = await _piece_of(session, payload)
    if not await _asking(session, piece):
        _queue(session, slot, piece, "status", payload.get("idempotency_key"), utc_now_naive())
    return None


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """What Studio is sent for a queued call: the approved text and the section's collection (stage publish), or just the piece, the attempt's key and its website item (stage status). No account name, no key."""
    request = run.request or {}
    piece = await session.get(Piece, uuid.UUID(str(request.get("piece_id") or "")))
    if piece is None:
        raise StudioError("That piece has gone since this was queued.")
    stage = "status" if request.get("stage") == "status" else "publish"
    out = publish.payload(piece, stage, await publish.collection_of(session, piece.publish_target))
    out["run_type"] = RUN_TYPE
    if request.get("idempotency_key"):
        out["idempotency_key"] = request["idempotency_key"]  # the key this call was queued for, echoed back by Studio
    if stage == "status":
        out["collection"] = await publish.collection_of(session, piece.publish_target)
    out["nothing_goes_live_from_the_crm"] = True
    return out


def _answer(run: StudioRunRecord, output: dict[str, Any] | None) -> dict[str, Any]:
    """Studio's answer as the exact keys, from the posted body kept on the run (the answer sits at the top level, not in an `output` key)."""
    from gtm.modules.content.publish_flow import RESULT_KEYS

    body = run.output if isinstance(run.output, dict) else (output or {})
    nested = body.get("data") if isinstance(body.get("data"), dict) else {}
    request = run.request or {}
    got = {key: body.get(key, nested.get(key)) for key in RESULT_KEYS}
    got["piece_id"] = got["piece_id"] or request.get("piece_id")
    got["stage"] = got["stage"] or request.get("stage")
    got["idempotency_key"] = got["idempotency_key"] or request.get("idempotency_key")
    return got


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """Take in the answer, once (the run is stamped). A repeat, an old key, or an answer after live changes nothing; a Studio answer that is not one the CRM knows is kept as the run's error."""
    run.status, run.ended_at, run.error = status, now, error
    if run.ingested_at is not None:
        return
    run.ingested_at = now
    from gtm.modules.content import publish_flow

    request = run.request or {}
    piece = await session.get(Piece, uuid.UUID(str(request["piece_id"]))) if request.get("piece_id") else None
    if piece is None:
        run.status, run.error = "failed", "That piece has gone."
        return
    answer = _answer(run, output)
    try:
        await publish_flow.apply_result(session, piece, answer)
    except Conflict as refused:
        run.status, run.error = "failed", str(refused)
        return
    if answer.get("status") == "failed":
        run.status, run.error = "failed", error or answer.get("error") or "The website step failed."
    else:
        run.status, run.error = "succeeded", None
    run.counts = {**(run.counts or {}), "publish_stage": answer.get("stage"), "publish_status": answer.get("status")}
