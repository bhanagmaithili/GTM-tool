"""Sorting posts into buckets with the Intent Tracking Agent's POSTS mode (spec 47.2), up to 15 at a time.

The answer comes back on its own, to the CRM's own address. A post the agent doesn't answer, or an agent that errors, leaves the post as it was,
unclassified, and the next tick sends it again. Nothing is dropped. Nothing is sent until an admin switches sorting on, on the LinkedIn watch list card.
"""
from __future__ import annotations

import dataclasses
import json
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import Studio, StudioError, StudioNotConnected, studio_client
from gtm.modules.linkedin_watch import match, watchlist
from gtm.modules.linkedin_watch.models import ClassifyBatchRecord, EngagementRecord, PostRecord
from gtm.modules.linkedin_watch.vocabulary import CATEGORIES, CLASSIFY_ATTEMPTS, CLASSIFY_BATCH, CLASSIFY_IN_FLIGHT, CLASSIFY_ROUTES, CLASSIFY_SLOT, CLASSIFY_WAITS
from gtm.modules.sourcing import connection
from gtm.modules.sourcing.answers import answer_in
from gtm.modules.sourcing.models import StudioJobSlotRecord

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_SENIORITY = ("cxo", "vp", "director", "manager", "ic", "org")


def callback_url() -> str:
    return connection.results_url().rsplit("/", 1)[0] + "/post-results"


def _clip(value: object, limit: int) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text[:limit] or None


async def query_for(session: AsyncSession, posts: list[PostRecord], now: datetime) -> str:
    """"POSTS: " and the JSON the agent expects: each post with who engaged on it and who its author is in the CRM."""
    engaged = (await session.scalars(select(EngagementRecord).where(EngagementRecord.post_ref.in_([post.id for post in posts])).order_by(EngagementRecord.seen_at))).all()
    by_post: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for row in engaged:
        by_post.setdefault(row.post_ref, []).append({"name": row.who_name, "company": row.who_company, "kind": row.kind, "comment_snippet": row.comment_snippet})
    body = {
        "posts": [
            {
                "post_id": str(post.id), "post_url": post.post_url, "post_author_name": post.author_name, "post_author_url": post.author_url, "post_author_headline": post.author_headline,
                "post_author_company": post.author_company, "post_text_snippet": post.text_snippet, "post_age": post.post_age, "engaged_by": by_post.get(post.id, [])[:10], "crm_match": match.crm_match_of(post),
            }
            for post in posts
        ],
        "competitors": await match.competitor_companies(session),
        "today": now.date().isoformat(),
    }  # fmt: skip
    return "POSTS: " + json.dumps(body, default=str)


async def _release(session: AsyncSession, batch_id: uuid.UUID) -> None:
    for post in (await session.scalars(select(PostRecord).where(PostRecord.classify_batch_id == batch_id))).all():
        post.classify_batch_id = None


async def send_due(session: AsyncSession, now: datetime, studio: Studio | None = None) -> int:
    """Send the next batch of waiting posts, if the agent's slot is on and fewer than three calls are out. Returns how many posts went."""
    slot = await session.get(StudioJobSlotRecord, CLASSIFY_SLOT)
    if slot is None or not slot.ready or not (await watchlist.settings_of(session)).classify_on:
        return 0
    for old in (await session.scalars(select(ClassifyBatchRecord).where(ClassifyBatchRecord.status == "sent", ClassifyBatchRecord.sent_at < now - CLASSIFY_WAITS))).all():
        old.status, old.ended_at, old.error = "expired", now, "No answer in time. Its posts go back in line."
        await _release(session, old.id)
    out = await session.scalar(select(func.count()).select_from(ClassifyBatchRecord).where(ClassifyBatchRecord.status == "sent")) or 0
    if out >= CLASSIFY_IN_FLIGHT:
        return 0
    posts = list((await session.scalars(
        select(PostRecord).where(PostRecord.classified_at.is_(None), PostRecord.archived_at.is_(None), PostRecord.classify_batch_id.is_(None), PostRecord.classify_attempts < CLASSIFY_ATTEMPTS)
        .order_by(PostRecord.first_seen_at).limit(CLASSIFY_BATCH).with_for_update(skip_locked=True)
    )).all())  # fmt: skip
    if not posts:
        return 0
    await match.match_posts(session, posts, now, refresh=True)
    batch = ClassifyBatchRecord(status="sent", post_count=len(posts), sent_at=now)
    session.add(batch)
    await session.flush()
    try:
        access = dataclasses.replace(await connection.agent_access(session), callback_url=callback_url())
        await (studio or studio_client()).run_agent(access, agent_id=slot.studio_id or "", query=await query_for(session, posts, now), metadata={"crm_batch_id": str(batch.id), "job": CLASSIFY_SLOT})
    except (StudioNotConnected, StudioError) as exc:
        batch.status, batch.ended_at, batch.error = "failed", now, str(exc)[:500]
        return 0
    for post in posts:
        post.classify_batch_id, post.classify_attempts = batch.id, post.classify_attempts + 1
    return len(posts)


def parse(answer: Any) -> list[dict[str, Any]]:
    """The agent's words as a list of per-post answers. It may wrap them in code fences, or in {"posts": [...]}."""
    if isinstance(answer, str):
        try:
            answer = json.loads(_FENCE.sub("", answer.strip()))
        except ValueError:
            return []
    if isinstance(answer, dict):
        answer = answer.get("posts") or answer.get("results") or answer.get("output")
    return [item for item in answer if isinstance(item, dict)] if isinstance(answer, list) else []


def _metadata(body: dict[str, Any]) -> dict[str, Any]:
    request = body.get("requestMetadata") if isinstance(body.get("requestMetadata"), dict) else {}
    inner = request.get("metadata") if isinstance(request.get("metadata"), dict) else body.get("metadata")
    return inner if isinstance(inner, dict) else {}


async def _post_of(session: AsyncSession, item: dict[str, Any]) -> PostRecord | None:
    try:
        post = await session.get(PostRecord, uuid.UUID(str(item.get("post_id"))))
    except ValueError:
        post = None
    if post is None and item.get("post_url"):
        post = await session.scalar(select(PostRecord).where(PostRecord.post_url == str(item["post_url"])).limit(1))
    return post


def _apply(post: PostRecord, item: dict[str, Any], now: datetime) -> bool:
    category, route = str(item.get("category") or "").strip().lower(), str(item.get("route") or "").strip().lower()
    if category not in CATEGORIES or route not in CLASSIFY_ROUTES:
        return False
    try:
        priority = min(5, max(1, int(item.get("priority") or 3)))
    except (TypeError, ValueError):
        priority = 3
    seniority = str(item.get("seniority") or "").strip().lower()
    company = item.get("company") if isinstance(item.get("company"), dict) else None
    post.category, post.route, post.priority, post.sub_type = category, route, priority, _clip(item.get("sub_type"), 40)
    post.seniority = seniority if seniority in _SENIORITY else None
    post.why, post.engage_angle = _clip(item.get("why"), 1000), _clip(item.get("engage_angle"), 1000)
    post.competitor_present, post.competitor_customer = bool(item.get("competitor_present")), bool(item.get("competitor_customer"))
    post.company_guess = {"name": _clip(company.get("name"), 200), "domain_guess": _clip(company.get("domain_guess"), 200)} if company else None
    post.classified_at, post.classify_batch_id = now, None
    return True


async def take(session: AsyncSession, body: dict[str, Any], now: datetime) -> dict[str, Any]:
    """The agent's callback. Posts it answered are classified. Anything it left out, or all of it when it failed, goes back in line."""
    try:
        batch = await session.get(ClassifyBatchRecord, uuid.UUID(str(_metadata(body).get("crm_batch_id"))), with_for_update=True)
    except ValueError:
        batch = None
    if batch is None:
        return {"ok": False, "error": "No batch with that crm_batch_id."}
    if batch.status in ("done", "failed"):
        return {"ok": True, "duplicate": True}
    said = str(body.get("status") or "").strip().lower()
    items = [] if said in ("failed", "failure", "error", "errored", "cancelled") else parse(answer_in(body))
    taken = 0
    for item in items:
        post = await _post_of(session, item)
        # A late answer still counts, but one post is classified once.
        if post is not None and post.classified_at is None and _apply(post, item, now):
            taken += 1
    await _release(session, batch.id)
    batch.status, batch.ended_at, batch.answered = ("done" if taken else "failed"), now, taken
    batch.error = None if taken else str(body.get("error") or "The agent's answer had nothing the CRM could read.")[:500]
    await session.commit()
    return {"ok": True, "classified": taken}


async def waiting(session: AsyncSession) -> tuple[int, int]:
    """Posts still to classify, and how many of those have used every try."""
    unclassified = and_(PostRecord.classified_at.is_(None), PostRecord.archived_at.is_(None))
    total = await session.scalar(select(func.count()).select_from(PostRecord).where(unclassified)) or 0
    stuck = await session.scalar(select(func.count()).select_from(PostRecord).where(unclassified, PostRecord.classify_attempts >= CLASSIFY_ATTEMPTS)) or 0
    return total, stuck
