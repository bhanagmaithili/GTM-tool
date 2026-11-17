"""X-8 intelligence feed: the Studio slot ``marketing.intel_suggest`` asks the Marketing agent for ideas, and its answer creates Suggested items.

OFF by default: the slot is seeded disabled, so nothing is asked and no Studio run is spent until Rakesh switches it on in Settings. Even then the agent can only ADD Suggested items; a person
(the channel's owner) accepts or rejects them, nothing is ever auto-accepted, and nothing is sent or posted. The answer arrives on the shared POST /api/v1/studio/results (found by its crm_run_id,
like the other Studio runs): ``{crm_run_id, idempotency_key, stage: "suggest", channel_id, suggestions: [...]}``.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.marketing_backlog import inputs, service
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES

SLOT = "marketing.intel_suggest"
RUN_TYPE = "backlog_suggest"
STAGE = "suggest"
MAX_CHANNELS = 10  # channels asked about in one weekly pass
PER_CALLBACK = 20  # suggestions taken from one answer, per channel
WEEKLY_GAP = timedelta(days=6)
OFF_MESSAGE = "Suggestions from the Marketing agent aren't switched on yet."
_FAILED = frozenset({"failed", "failure", "error", "errored", "cancelled"})


async def unavailable(session: AsyncSession) -> str | None:
    """Why the agent can't be asked now, in plain words; None when it can."""
    slot = await session.get(StudioJobSlotRecord, SLOT)
    return None if slot is not None and slot.ready else OFF_MESSAGE


async def _active_run(session: AsyncSession, channel_id: uuid.UUID) -> StudioRunRecord | None:
    return await session.scalar(
        select(StudioRunRecord).where(StudioRunRecord.job_slot == SLOT, StudioRunRecord.status.in_(ACTIVE_RUN_STATES), StudioRunRecord.request["channel_id"].astext == str(channel_id)).limit(1)
    )


async def queue_for(session: AsyncSession, channel: ChannelRecord, by_id: uuid.UUID | None, now: datetime) -> StudioRunRecord | None:
    """Queue one run for a channel. None when one is already on its way, or the slot is not ready (the caller says why). The Studio tick starts it."""
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if slot is None or not slot.ready or await _active_run(session, channel.id) is not None:
        return None
    run = StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, started_by_id=by_id, queued_at=now, counts={}, skipped=[],
        request={"run_type": RUN_TYPE, "stage": STAGE, "channel_id": str(channel.id), "idempotency_key": uuid.uuid4().hex},
    )  # fmt: skip
    session.add(run)
    return run


async def weekly(session: AsyncSession, now: datetime) -> int:
    """For the weekly beat: ask about each channel that has not been asked in the last 6 days (at most 10 per pass, the longest-waiting first). Does nothing while the slot is OFF."""
    if await unavailable(session) is not None:
        return 0
    last: dict[str, datetime] = {}
    for run in (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == SLOT, StudioRunRecord.queued_at >= now - timedelta(days=60)))).all():
        cid = (run.request or {}).get("channel_id")
        if cid and run.queued_at > last.get(cid, datetime.min):
            last[cid] = run.queued_at
    due = [c for c in (await session.scalars(select(ChannelRecord).where(ChannelRecord.points_to_motion.is_(None)).order_by(ChannelRecord.sort_order, ChannelRecord.name))).all() if last.get(str(c.id), datetime.min) <= now - WEEKLY_GAP]  # a channel that only points at another motion has nothing of its own to ask about
    due.sort(key=lambda c: last.get(str(c.id), datetime.min))
    made = 0
    for channel in due[:MAX_CHANNELS]:
        made += await queue_for(session, channel, None, now) is not None
    return made


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """The request the agent gets for one channel: who and what, what is already in the backlog (so it doesn't repeat), what was rejected, and the read-only inputs the CRM has."""
    request = run.request or {}
    channel = await session.get(ChannelRecord, uuid.UUID(str(request.get("channel_id")))) if request.get("channel_id") else None
    if channel is None:
        raise StudioError("That channel has gone from the Marketing plan since this was queued.")
    motion = await session.get(MotionRecord, channel.motion_id)
    kept = (await session.scalars(select(Item).where(Item.channel_id == channel.id, Item.status.in_(("accepted", "scheduled"))).order_by(Item.accepted_at, Item.id).limit(100))).all()
    rejected = (await session.scalars(select(Item).where(Item.channel_id == channel.id, Item.status == "rejected").order_by(Item.updated_at.desc()).limit(20))).all()
    payload_inputs: dict[str, Any] = {name: [] for name in inputs.EMPTY_INPUTS}  # no CRM source yet: empty lists, never invented
    payload_inputs["call_mentions"] = await inputs.call_mentions(session)
    payload_inputs["search_rows"] = await inputs.search_rows(session)
    payload_inputs["approved_facts"] = await inputs.approved_facts(session)
    return {
        "run_type": RUN_TYPE, "crm_run_id": str(run.id), "idempotency_key": request.get("idempotency_key") or run.id.hex, "stage": STAGE,
        "channel_id": str(channel.id), "channel_name": channel.name, "motion": (motion.letter or motion.key) if motion else None, "channel_type": None, "target_output": None,
        "accepted_backlog": [{"id": str(i.id), "title": i.title} for i in kept], "recent_rejections": [{"title": i.title, "reason": i.reject_reason or ""} for i in rejected],
        "inputs": payload_inputs, "input_notes": {} if await inputs.has_search_data(session) else {"search_rows": "no search data yet"}, "nothing_is_sent": True,
    }  # fmt: skip


def fingerprint_of(title: str) -> str:
    return "t:" + hashlib.sha1(service.normalise(title).encode()).hexdigest()[:24]  # noqa: S324  (a key, not a secret)


def _evidence(raw: Any) -> list[dict[str, str]]:
    out = []
    for entry in raw if isinstance(raw, list) else []:
        if isinstance(entry, dict) and any(entry.get(k) for k in ("source", "ref", "excerpt")):
            out.append({k: str(entry[k])[:600] for k in ("source", "ref", "excerpt") if entry.get(k)})
    return out[:10]


def _text(value: Any, limit: int) -> str | None:
    return str(value).strip()[:limit] or None if value is not None else None


async def _known_facts(session: AsyncSession, raw: Any) -> tuple[list[str], int]:
    """The fact ids that exist in the approved facts store; the rest are dropped (and counted)."""
    wanted: list[uuid.UUID] = []
    for value in raw if isinstance(raw, list) else []:
        try:
            wanted.append(uuid.UUID(str(value)))
        except ValueError:
            continue
    found = {f for f in (await session.scalars(select(Fact.id).where(Fact.id.in_(wanted)))).all()} if wanted else set()
    kept = [str(i) for i in dict.fromkeys(wanted) if i in found]
    return kept, len(raw if isinstance(raw, list) else []) - len(kept)


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: Any, error: str | None, now: datetime, partial: bool = False) -> None:
    """Take in the agent's answer, once: each suggestion becomes a Suggested item unless the channel already has it (same fingerprint, same title, rejected, or posted). Never Accepted."""
    if run.ingested_at is not None:
        return  # already taken in: a direct call (a replay, a retry) must not flip an ingested run
    run.status, run.ended_at, run.error = status, now, error
    body = run.output if isinstance(run.output, dict) else {}
    answer = next((c for c in (body, output, body.get("output"), body.get("result")) if isinstance(c, dict) and "suggestions" in c), {})  # the contract's top-level shape first; the older output / result wrappers still read
    if str(body.get("status") or "").lower() in _FAILED or ("suggestions" not in answer and status == "failed" and error):
        run.status, run.ingested_at = "failed", now
        run.counts = {**(run.counts or {}), "created": 0, "note": error or "Studio marked the run failed."}
        return
    # The channel and the key are the ones the CRM put in the request, never the answer's: an answer cannot move its ideas to another channel, and a key the agent reuses cannot make a later run's answer be skipped.
    request = run.request or {}
    try:
        channel = await session.get(ChannelRecord, uuid.UUID(str(request.get("channel_id")))) if request.get("channel_id") else None
    except ValueError:
        channel = None
    if not isinstance(answer.get("suggestions"), list) or channel is None:
        run.status, run.error, run.ingested_at = "failed", "Studio's answer had no suggestions list for a channel in the plan.", now
        return
    if answer.get("channel_id") not in (None, "") and str(answer["channel_id"]) != str(channel.id):
        run.status, run.error, run.ingested_at = "failed", "Studio's answer was for a different channel than the one asked about, so nothing was taken in.", now
        run.counts = {**(run.counts or {}), "created": 0}
        return
    key = str(request.get("idempotency_key") or run.id.hex)[:120]
    if await session.scalar(select(Item.id).where(Item.channel_id == channel.id, Item.idempotency_key == key).limit(1)) is not None:
        run.status, run.error, run.ingested_at = "succeeded", None, now
        run.counts = {**(run.counts or {}), "created": 0, "note": "This answer was already taken in."}
        return
    created, skipped, dropped = 0, [], 0
    for raw in answer["suggestions"][:PER_CALLBACK]:
        suggestion = raw if isinstance(raw, dict) else {}
        title = _text(suggestion.get("title"), 300)
        if not title or len(title) < 3:
            skipped.append({"title": title or "", "reason": "no title"})
            continue
        finger, dedupe = _text(suggestion.get("fingerprint"), 120) or fingerprint_of(title), service.normalise(title)
        if (why := await service.duplicate_reason(session, channel, key=dedupe, fingerprint=finger)) is not None:
            skipped.append({"title": title, "reason": why})
            continue
        facts, gone = await _known_facts(session, suggestion.get("fact_ids"))
        dropped += gone
        priority = suggestion.get("priority")
        item = Item(
            id=uuid.uuid4(), channel_id=channel.id, kind="content_topic", title=title, why_now=_text(suggestion.get("why_now"), 2000), evidence=_evidence(suggestion.get("evidence")), target_phrase=_text(suggestion.get("target_phrase"), 300),
            audience=_text(suggestion.get("audience"), 300), angle=_text(suggestion.get("angle"), 300), suggested_format=_text(suggestion.get("suggested_format"), 60), fact_ids=facts,
            priority=min(5, max(1, priority)) if isinstance(priority, int) and not isinstance(priority, bool) else None, source="agent", status="suggested", fingerprint=finger, dedupe_key=dedupe, idempotency_key=key,
            studio_run_id=run.id, created_at=now, updated_at=now,
        )  # fmt: skip
        session.add(item)
        await session.flush()
        service.log(session, item, None, "created", "Suggested by the Marketing agent.", now)
        created += 1
    note = f"{created} suggested, {len(skipped)} left out as already covered or empty" + (f", {dropped} unknown fact reference{'s' if dropped != 1 else ''} dropped" if dropped else "") + "."
    run.status, run.error, run.ingested_at, run.skipped = "succeeded", None, now, skipped  # the shared route says "couldn't be read" for an answer it has no wrapper key for; this one was read
    run.counts = {**(run.counts or {}), "created": created, "skipped": len(skipped), "dropped_fact_ids": dropped, "note": note}
