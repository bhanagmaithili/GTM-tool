"""Each researched account's own review workflow in Studio (spec 5.4 and 8.4), driven by the tick.

Start one when an account arrives, answer its gate with what the reviewer decided, and watch for the re-research a comment
asks for. Everything here is safe to run again, and one account's trouble doesn't stop the others.
"""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import Studio, StudioError, StudioNotConnected
from gtm.modules.sourcing import ingest
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import GateAnswerRecord, SourcingAccountRecord, StudioJobSlotRecord
from gtm.modules.sourcing.vocabulary import OPEN_STATUSES, REVIEW_SLOT
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)

_a = SourcingAccountRecord
_g = GateAnswerRecord
_BATCH = 20
_MAX_ATTEMPTS = 12
_MAX_BACKOFF_MINUTES = 60


async def _one_at_a_time(session: AsyncSession, ids: list[uuid.UUID], claim: Callable[[uuid.UUID], Any], work: Callable[[Any], Awaitable[None]]) -> int:
    """Each row in its own transaction, claimed with SKIP LOCKED. Studio being unreachable ends this pass; it's asked again next tick."""
    await session.commit()
    done = 0
    for row_id in ids:
        found = await session.scalar(claim(row_id))
        if found is None:
            await session.commit()
            continue
        try:
            await work(found)
            await session.commit()
            done += 1
        except StudioNotConnected:
            await session.rollback()
            break
        except Exception:
            await session.rollback()
            logger.exception("sourcing: review loop step failed for %s", row_id)
    return done


async def start_pending(session: AsyncSession, studio: Studio) -> int:
    slot = await session.get(StudioJobSlotRecord, REVIEW_SLOT)
    if slot is None or not slot.enabled or not slot.studio_id:
        return 0
    workflow_id = slot.studio_id
    # Decided before its workflow started: nothing in Studio needs to hear about it.
    closed = select(_a.id).where(_a.review_loop_state == "pending", _a.status.not_in(OPEN_STATUSES))
    await session.execute(update(_g).where(_g.status == "pending", _g.sourcing_account_id.in_(closed)).values(status="skipped"))
    await session.execute(update(_a).where(_a.review_loop_state == "pending", _a.status.not_in(OPEN_STATUSES)).values(review_loop_state="none"))
    ids = list((await session.scalars(select(_a.id).where(_a.review_loop_state == "pending", _a.is_test.is_(False)).order_by(_a.created_at).limit(_BATCH))).all())

    async def begin(row: SourcingAccountRecord) -> None:
        data = json.dumps({**(row.research or {}), "past_context": row.past_context}, default=str)
        try:
            row.review_execution_id = await studio.start(workflow_id, {"domain": row.domain, "data": data})
        except StudioNotConnected:
            raise
        except StudioError as exc:
            # It stays pending and is tried again; the error shows on the account.
            row.review_loop_error = str(exc)
            return
        row.review_loop_state, row.review_loop_error = "started", None

    claim = lambda row_id: select(_a).where(_a.id == row_id, _a.review_loop_state == "pending").with_for_update(skip_locked=True).execution_options(populate_existing=True)  # noqa: E731
    return await _one_at_a_time(session, ids, claim, begin)


async def send_answers(session: AsyncSession, studio: Studio, now: datetime) -> int:
    """Deliver what's due, oldest first and one per account, so a comment can't overtake the decision before it."""
    older = _g.__table__.alias("older")
    due = (await session.execute(
        select(_g.id).join(_a, _a.id == _g.sourcing_account_id).where(
            _g.status == "pending", _g.next_attempt_at <= now, _a.review_execution_id.is_not(None),
            ~exists().where(older.c.sourcing_account_id == _g.sourcing_account_id, older.c.status == "pending", older.c.created_at < _g.created_at),
        ).order_by(_g.created_at).limit(_BATCH)
    )).scalars().all()  # fmt: skip

    async def deliver(answer: GateAnswerRecord) -> None:
        row = await session.get(_a, answer.sourcing_account_id)
        try:
            await studio.answer_gate(row.review_execution_id or "", answer.answer)
        except StudioNotConnected:
            raise
        except StudioError as exc:
            answer.attempts += 1
            answer.last_error = str(exc)
            if answer.attempts >= _MAX_ATTEMPTS:
                answer.status = "failed"
            answer.next_attempt_at = now + timedelta(minutes=min(2**answer.attempts, _MAX_BACKOFF_MINUTES))
            return
        answer.status, answer.sent_at, answer.last_error = "sent", now, None

    claim = lambda answer_id: select(_g).where(_g.id == answer_id, _g.status == "pending").with_for_update(skip_locked=True).execution_options(populate_existing=True)  # noqa: E731
    return await _one_at_a_time(session, list(due), claim, deliver)


def read_resubmission(execution: dict[str, Any], execution_id: str) -> tuple[dict[str, Any], list[Any], str] | None:
    """A re-research in an execution: (research, changes, its key). The first pass has no ``changes`` or ``comment_addressed``, so it isn't mistaken for one."""
    variables = (execution.get("context") or {}).get("vars") or {}
    for candidate in ((variables.get("publish") or {}).get("output"), execution.get("lastOutput")):
        parsed = ingest.parse_output(candidate)
        if parsed:
            found = parse_resubmission(parsed, execution_id)
            if found:
                return found
    return None


def parse_resubmission(output: dict[str, Any], execution_id: str) -> tuple[dict[str, Any], list[Any], str] | None:
    research = output["research"] if isinstance(output.get("research"), dict) else output
    changes = output.get("changes") or research.get("changes") or []
    is_one = output.get("event") == "account.resubmitted" or changes or research.get("what_changed") or research.get("comment_addressed")
    if not is_one:
        return None
    round_value = output.get("round") if output.get("round") is not None else research.get("round")
    fingerprint = round_value if round_value is not None else hashlib.sha256(json.dumps(output, sort_keys=True, default=str).encode()).hexdigest()[:16]
    return research, changes if isinstance(changes, list) else [changes], f"{execution_id}:{fingerprint}"


def apply_resubmission(row: SourcingAccountRecord, research: dict[str, Any], changes: list[Any], key: str, now: datetime, rates: dict[str, float]) -> bool:
    """Keep the old version, take the new one. The same key twice changes nothing, however it arrived."""
    if row.last_resubmit_key == key or row.status != "rework_requested":
        return False
    row.research_history = [*(row.research_history or []), {"research": row.research, "run_id": row.run_id, "round": row.review_round, "at": now.isoformat()}]
    ingest.apply_research(row, {**(row.research or {}), **research, "changes": changes}, row.run_id, rates)
    row.status, row.last_resubmit_key, row.review_round, row.review_loop_error, row.resubmitted_at, row.updated_at = "resubmitted", key, row.review_round + 1, None, now, now
    return True


async def poll_rework(session: AsyncSession, studio: Studio, now: datetime) -> int:
    """Accounts waiting on Studio, whose comment it has taken. Phase 2 replaces this with ``account.resubmitted`` events."""
    rates = sourcing_settings.rates_of(await sourcing_settings.load(session))
    ids = list((await session.scalars(
        select(_a.id).where(
            _a.status == "rework_requested", _a.review_execution_id.is_not(None), _a.review_loop_state == "started",
            ~exists().where(_g.sourcing_account_id == _a.id, _g.status == "pending"),
        ).order_by(_a.updated_at).limit(_BATCH)
    )).all())  # fmt: skip

    async def look(row: SourcingAccountRecord) -> None:
        try:
            execution = await studio.execution(row.review_execution_id or "")
        except StudioNotConnected:
            raise
        except StudioError as exc:
            row.review_loop_error = str(exc)
            return
        found = read_resubmission(execution, row.review_execution_id or "")
        if found and apply_resubmission(row, found[0], found[1], found[2], now, rates):
            return
        if execution.get("status") == "failed":
            # Nothing more is coming: hand it back to the reviewer, who can still approve or ignore it here.
            row.status, row.review_loop_state, row.review_loop_error, row.updated_at = "pending_review", "failed", str(execution.get("error") or "Studio's review workflow failed."), now

    claim = lambda row_id: select(_a).where(_a.id == row_id, _a.status == "rework_requested").with_for_update(skip_locked=True).execution_options(populate_existing=True)  # noqa: E731
    return await _one_at_a_time(session, ids, claim, look)


async def tick(session: AsyncSession, studio: Studio, now: datetime | None = None) -> dict[str, int]:
    current = now or utc_now_naive()
    started = await start_pending(session, studio)
    sent = await send_answers(session, studio, current)
    reworked = await poll_rework(session, studio, current)
    return {"loops_started": started, "answers_sent": sent, "rework_checked": reworked}
