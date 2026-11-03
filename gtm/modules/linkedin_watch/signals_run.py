"""Posts at companies we don't know, sent to the Sourcing 3 workflow as signals (spec 47.4).

At most 20 accounts a day, and a domain once in 90 days, counted from what was sent. Nothing goes until the sourcing.signals slot has its webhook
in Settings → Agents & Workflows. The run is an ordinary Studio run, so its result lands where Sourcing's do: each Target in its own motion's queue,
M3 in the partner queue. Once Annie approves an account and it has an owner, the post that found it becomes that owner's first engage item.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import Studio, StudioError, StudioNotConnected, studio_client
from gtm.modules.accounts.repo import find_by_domains
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch.models import EngageItemRecord, EngagementRecord, PostRecord, SourcingSendRecord
from gtm.modules.linkedin_watch.vocabulary import COMPETITOR_KINDS, LIST_ZONE, SIGNALS_DAILY, SIGNALS_DOMAIN_DAYS, SIGNALS_PER_ACCOUNT, SIGNALS_SLOT
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.clock import zone_for
from gtm.platform.secrets import unseal


def _domain(post: PostRecord) -> str:
    guess = post.company_guess or {}
    return root_domain(guess.get("domain_guess") or post.crm_domain or "")


def _action(post: PostRecord, engagements: list[EngagementRecord]) -> str:
    if any(row.kind in COMPETITOR_KINDS for row in engagements):
        return "engaged_competitor_post"
    return "commented" if any(row.source == "signado" and row.kind == "comment" for row in engagements) else "posted"


async def _signal(session: AsyncSession, post: PostRecord, engagements: list[EngagementRecord]) -> dict[str, Any]:
    score = None
    linked = [row.signal_id for row in engagements if row.signal_id]
    if linked:
        extra = (await session.scalar(select(IntentSignalRecord.extra).where(IntentSignalRecord.id == linked[0]))) or {}
        score = extra
    return {
        "id": str(post.id), "person": post.author_name, "title": post.author_headline, "action": _action(post, engagements), "post_text": post.text_snippet, "post_url": post.post_url,
        "source": "signado" if any(row.source == "signado" for row in engagements) else "competitor_watch", "signado_score": (score or {}).get("ai_score"),
        "signado_reason": (score or {}).get("fit_reason"), "at": post.first_seen_at.isoformat(),
    }  # fmt: skip


def _today_start(now: datetime) -> datetime:
    zone = zone_for(LIST_ZONE)
    local = now.replace(tzinfo=timezone.utc).astimezone(zone)
    return datetime.combine(local.date(), datetime.min.time(), tzinfo=zone).astimezone(timezone.utc).replace(tzinfo=None)


async def send_due(session: AsyncSession, now: datetime, studio: Studio | None = None) -> int:
    """Send the next group of unknown companies. Returns how many accounts went."""
    slot = await session.get(StudioJobSlotRecord, SIGNALS_SLOT)
    if slot is None or not slot.ready:
        return 0
    if await session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot == SIGNALS_SLOT, StudioRunRecord.status.in_(ACTIVE_RUN_STATES)).limit(1)):
        return 0
    candidates = (await session.scalars(
        select(PostRecord).where(PostRecord.route == "sourcing", PostRecord.classified_at.is_not(None), PostRecord.sourcing_at.is_(None), PostRecord.archived_at.is_(None)).order_by(PostRecord.is_test, PostRecord.priority, PostRecord.classified_at).limit(200)
    )).all()  # fmt: skip
    if not candidates:
        return 0
    # A test run is made only from test posts, and only when there are no real ones waiting.
    test = candidates[0].is_test
    candidates = [post for post in candidates if post.is_test == test]
    by_domain: dict[str, list[PostRecord]] = {}
    for post in candidates:
        by_domain.setdefault(_domain(post), []).append(post)
    recent = {domain for domain in (await session.scalars(select(SourcingSendRecord.domain).where(SourcingSendRecord.sent_at > now - timedelta(days=SIGNALS_DOMAIN_DAYS), SourcingSendRecord.is_test.is_(test)))).all()}
    known = set((await find_by_domains(session, [domain for domain in by_domain if domain])).keys())
    room = SIGNALS_DAILY - (await session.scalar(select(func.count(func.distinct(SourcingSendRecord.domain))).where(SourcingSendRecord.sent_at >= _today_start(now), SourcingSendRecord.is_test.is_(test))) or 0)
    chosen: dict[str, list[PostRecord]] = {}
    for domain, group in by_domain.items():
        note = "no_domain" if not domain else "known" if domain in known else "recent" if domain in recent else "capped" if len(chosen) >= max(room, 0) else None
        if note == "capped":
            continue  # Tomorrow's, not a no.
        if note:
            for post in group:
                post.sourcing_at, post.sourcing_note = now, note
            continue
        chosen[domain] = group
    if not chosen:
        return 0
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=SIGNALS_SLOT, workflow_id=slot.studio_id, status="queued", section="sales", motion=None, is_test=test, queued_at=now, counts={}, skipped=[])
    accounts = []
    for domain, group in chosen.items():
        signals = []
        for post in group[:SIGNALS_PER_ACCOUNT]:
            engagements = (await session.scalars(select(EngagementRecord).where(EngagementRecord.post_ref == post.id))).all()
            signals.append(await _signal(session, post, list(engagements)))
        accounts.append({"domain": domain, "company_name": ((group[0].company_guess or {}).get("name") or group[0].author_company or domain), "signals": signals})
    text = json.dumps({"crm_run_id": str(run.id), "run_type": "signals", "accounts": accounts}, default=str)
    try:
        url = unseal(slot.webhook_sealed)
        if not url:
            raise StudioNotConnected(f"The {SIGNALS_SLOT} slot has no webhook. An admin can add it in Settings → Agents & Workflows.")
        await (studio or studio_client()).trigger_workflow(url, {"data": text})
    except (StudioNotConnected, StudioError):
        return 0  # Nothing was marked, so the next tick tries the same posts.
    run.status, run.started_at, run.execution_id, run.request = "running", now, str(run.id), {"domains": list(chosen), "post_ids": [str(post.id) for group in chosen.values() for post in group]}
    session.add(run)
    await session.flush()
    for domain, group in chosen.items():
        for post in group:
            post.sourcing_at, post.sourcing_note = now, "sent"
        session.add(SourcingSendRecord(domain=domain, post_ref=group[0].id, run_id=run.id, sent_at=now, is_test=test))
    return len(chosen)


async def first_items(session: AsyncSession, account: SourcingAccountRecord, now: datetime) -> int:
    """Annie approved an account that came from posts and it has an owner: the posts that found it become the first things to engage on (47.4)."""
    research = account.research if isinstance(account.research, dict) else {}
    ids = []
    for value in research.get("signal_ids") or []:
        try:
            ids.append(uuid.UUID(str(value)))
        except ValueError:
            continue
    if not ids or account.company_id is None:
        return 0
    made = 0
    for post in (await session.scalars(select(PostRecord).where(PostRecord.id.in_(ids)))).all():
        values = dict(
            id=uuid.uuid4(), post_ref=post.id, company_id=account.company_id, user_id=None, route="account_owner", kind="post", category=post.category, sub_type=post.sub_type, high_intent=post.category == "high_intent",
            deal_risk=False, priority=post.priority or 3, why=post.why, engage_angle=post.engage_angle, person_name=post.author_name, person_url=post.author_url, created_at=now, is_test=post.is_test,
        )  # fmt: skip
        made += (await session.execute(insert(EngageItemRecord).values(**values).on_conflict_do_nothing())).rowcount or 0
    return made
