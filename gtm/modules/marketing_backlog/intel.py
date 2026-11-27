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

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.client_facts import anonymise
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.content_sequences import internal_links
from gtm.modules.marketing_backlog import guidelines, inputs, published, service
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.types import utc_now_naive

SLOT = "marketing.intel_suggest"
RUN_TYPE = "backlog_suggest"
STAGE = "suggest"
MAX_CHANNELS = 10  # channels asked about in one weekly pass
PER_CALLBACK = 20  # suggestions taken from one answer, per channel
COUNTS = (3, 5)  # how many ideas one ask may request (Studio's contract); the default is 4
DEFAULT_COUNT = 4
THEME_MAX = 300
CONFIDENCE_PRIORITY = {"high": 2, "medium": 3, "low": 4}  # Studio's confidence read as the item's priority (1 to 5)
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


async def queue_for(session: AsyncSession, channel: ChannelRecord, by_id: uuid.UUID | None, now: datetime, *, theme: str | None = None, count: int | None = None) -> StudioRunRecord | None:
    """Queue one run for a channel. None when one is already on its way, or the slot is not ready (the caller says why). The Studio tick starts it. ``theme`` (a person's typed theme: every idea must serve it) and ``count`` (3 to 5) ride in the request."""
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if slot is None or not slot.ready or await _active_run(session, channel.id) is not None:
        return None
    run = StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, started_by_id=by_id, queued_at=now, counts={}, skipped=[],
        request={"run_type": RUN_TYPE, "stage": STAGE, "channel_id": str(channel.id), "idempotency_key": uuid.uuid4().hex, **({"theme": theme.strip()[:THEME_MAX]} if theme and theme.strip() else {}), **({"count": count} if count else {})},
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


_FORMATS = (("comparison", "comparison"), ("page", "page"), ("article", "article"), ("blog", "article"), ("post", "post"), ("linkedin", "post"))


def format_of(channel_name: str) -> str:
    """The kind of thing a channel makes, in Studio's words (page, article, comparison, post, other), read from the channel's name in the plan."""
    lower = channel_name.lower()
    return next((kind for word, kind in _FORMATS if word in lower), "other")


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """The request the agent gets for one channel, in Studio's keys: the channel, its format and motion, an optional typed theme and a count (3 to 5), the approved facts it may cite, the titles already live, and the ideas already open or rejected (so it does not repeat them)."""
    request = run.request or {}
    channel = await session.get(ChannelRecord, uuid.UUID(str(request.get("channel_id")))) if request.get("channel_id") else None
    if channel is None:
        raise StudioError("That channel has gone from the Marketing plan since this was queued.")
    motion = await session.get(MotionRecord, channel.motion_id)
    open_titles = (await session.scalars(select(Item.title).where(Item.channel_id == channel.id, Item.status.in_(("suggested", "accepted", "scheduled"))).order_by(Item.updated_at.desc(), Item.id).limit(100))).all()
    rejected = (await session.scalars(select(Item.title).where(Item.channel_id == channel.id, Item.status == "rejected").order_by(Item.updated_at.desc()).limit(20))).all()  # told too, so a rejected idea is not asked for again
    rows = await inputs.search_rows(session)
    count = request.get("count")
    payload: dict[str, Any] = {
        "run_type": RUN_TYPE, "crm_run_id": str(run.id), "idempotency_key": request.get("idempotency_key") or run.id.hex, "stage": STAGE, "channel_id": str(channel.id), "nothing_is_sent": True,
        "channel": channel.name, "format": format_of(channel.name), "motion": (motion.letter or motion.key) if motion else None, "count": count if isinstance(count, int) and COUNTS[0] <= count <= COUNTS[1] else DEFAULT_COUNT,
        "approved_facts": await inputs.approved_facts(session), "published_titles": await inputs.published_titles(session, rows), "existing_suggestions": list(dict.fromkeys([*open_titles, *rejected])),
    }  # fmt: skip
    payload["internal_links"] = payload["site_map"] = await internal_links.for_brief(session, channel=channel.name, program=None, hidden=await inputs.hidden_names(session))  # additive: live pages of ours (title, url) so ideas can build on what is already posted
    for key, value in (("theme", str(request.get("theme") or "").strip()), ("search_gaps", inputs.search_gaps(rows)), ("competitors", await inputs.claim_competitors(session))):
        if value:
            payload[key] = value
    payload.update(await guidelines.for_request(session, channel=channel))  # additive, only while the writing-guidelines switch is on
    hidden = await inputs.hidden_names(session)  # the last guard: an anonymised customer is never named to Studio, not even in a typed theme or a title
    return anonymise.scrub_deep(payload, hidden) if hidden else payload


def fingerprint_of(title: str) -> str:
    return "t:" + hashlib.sha1(service.normalise(title).encode()).hexdigest()[:24]  # noqa: S324  (a key, not a secret)


def _link(entry: dict[str, Any]) -> str | None:
    url = str(entry.get("url") or entry.get("ref") or "").strip()
    return url if url.lower().startswith(("http://", "https://")) else None


def _evidence(raw: Any, secondary: Any = None) -> list[dict[str, str]]:
    """Studio's ``{url, type, note}`` (or the older ``{source, ref, excerpt}``) stored as ``{source, ref, excerpt}``; the secondary queries ride along as one more entry."""
    out = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        shown = {"source": entry.get("type") or entry.get("source"), "ref": entry.get("url") or entry.get("ref"), "excerpt": entry.get("note") or entry.get("excerpt")}
        if any(shown.values()):
            out.append({k: str(v)[:600] for k, v in shown.items() if v})
    queries = [str(q).strip() for q in secondary if str(q).strip()] if isinstance(secondary, list) else []
    if queries:
        out.append({"source": "secondary_queries", "excerpt": "; ".join(queries)[:600]})
    return out[:10]


def _text(value: Any, limit: int) -> str | None:
    """The text, trimmed. Over the limit it is cut at a word end and marked with an ellipsis (never mid-word: "88% reduction in configura"), and the result is never longer than the limit."""
    if value is None:
        return None
    text = str(value).strip()
    if len(text) > limit:
        cut = text[: limit - 1]
        text = (cut.rsplit(None, 1)[0] if " " in cut and not text[limit - 1 : limit].isspace() else cut).rstrip(" ,;:-") + "…"
    return text or None


async def _known_facts(session: AsyncSession, raw: Any) -> tuple[list[str], int]:
    """The fact ids that are approved and unexpired in the approved facts store; the rest are dropped (and counted)."""
    wanted: list[uuid.UUID] = []
    for value in raw if isinstance(raw, list) else []:
        try:
            wanted.append(uuid.UUID(str(value)))
        except ValueError:
            continue
    today = utc_now_naive().date()
    found = {f for f in (await session.scalars(select(Fact.id).where(Fact.id.in_(wanted), Fact.status == "approved", or_(Fact.expires_on.is_(None), Fact.expires_on >= today)))).all()} if wanted else set()  # only an approved, unexpired fact may back an idea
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
    live_titles = await inputs.published_titles(session)  # everything already live: an idea that repeats one is left out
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
        if (live := published.overlaps(title, live_titles)) is not None:
            skipped.append({"title": title, "reason": f"already published: {live}"})  # only non-overlapping topics
            continue
        if not any(_link(e) for e in suggestion.get("evidence") or [] if isinstance(e, dict)):
            skipped.append({"title": title, "reason": "no evidence link"})  # Studio drops these too; a suggestion nobody can check is not worth a person's time
            continue
        facts, gone = await _known_facts(session, suggestion.get("fact_ids"))
        dropped += gone
        priority = CONFIDENCE_PRIORITY.get(str(suggestion.get("confidence") or "").lower(), suggestion.get("priority"))
        item = Item(
            id=uuid.uuid4(), channel_id=channel.id, kind="content_topic", title=title, why_now=_text(suggestion.get("why_now"), 2000), evidence=_evidence(suggestion.get("evidence"), suggestion.get("secondary_queries")), target_phrase=_text(suggestion.get("target_query") or suggestion.get("target_phrase"), 300),
            audience=_text(suggestion.get("audience") or request.get("audience"), 300), angle=_text(suggestion.get("angle"), 300), suggested_format=_text(suggestion.get("format") or suggestion.get("suggested_format"), 60), fact_ids=facts,
            priority=min(5, max(1, priority)) if isinstance(priority, int) and not isinstance(priority, bool) else None, source="agent", status="suggested", fingerprint=finger, dedupe_key=dedupe, idempotency_key=key,
            studio_run_id=run.id, created_at=now, updated_at=now,
        )  # fmt: skip
        session.add(item)
        await session.flush()
        service.log(session, item, None, "created", "Suggested by the Marketing agent.", now)
        created += 1
    asked_partial = partial or status == "partial" or str(body.get("status") or "").lower() == "partial"
    note = ("partial answer: " if asked_partial else "") + f"{created} suggested, {len(skipped)} left out as already covered or empty" + (f", {dropped} unknown fact reference{'s' if dropped != 1 else ''} dropped" if dropped else "") + "."
    await service.refresh_todo(session, channel.id, now)  # the channel's "Review N new ideas" item
    run.status, run.error, run.ingested_at, run.skipped = "succeeded", None, now, skipped  # the shared route says "couldn't be read" for an answer it has no wrapper key for; this one was read
    run.counts = {**(run.counts or {}), "created": created, "skipped": len(skipped), "dropped_fact_ids": dropped, "note": note, **({"agent_notes": _text(answer.get("notes"), 1000)} if answer.get("notes") else {}), **({"agent_issues": [str(i)[:300] for i in answer["issues"][:10]]} if isinstance(answer.get("issues"), list) and answer["issues"] else {})}
