"""TSIA research for a blog slot (Harika's blog step 4): a click asks the Studio agent "TSIA Scraper" about the slot's topic, and its findings (a tsia.com page, a summary and, when stated, a statistic) wait on the slot for the author to keep or drop.

CLICK ONLY, behind the slot being switched on in Settings > Agents & Workflows (an admin pastes nothing: the slot already names the agent) and a small DAILY LIMIT of runs for the whole team (India time, counted in the Marketing settings map). One run at a time per slot. A run is a paid Studio run,
so the screen asks first. The agent is asynchronous: the click queues the run, the Studio dispatcher sends it, and the answer comes back to the CRM later (``tsia_slot.finish``), so the box shows "running" until then.
Only the findings the author keeps reach the writer, as research items with their TSIA links (``items``). Nothing here drafts, posts or sends, and no model is used here.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import trending, tsia_slot
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable

SLOT = tsia_slot.SLOT
KEY = tsia_slot.KEY
USAGE_KEY = "content_tsia_usage"  # {"day": "2026-12-02", "runs": 2} in the Marketing settings map
DAILY_LIMIT = 5
OPEN = ("queued", "running")
STALE_AFTER_MINUTES = 60  # a "running" slot with no run behind it, or one older than this, can be run again
NOT_ON = "TSIA research is not switched on yet. An admin turns it on in Settings → Agents & Workflows (the slot marketing.research.tsia)."


class Finding(BaseModel):
    title: str
    url: str
    summary: str = ""
    stat: str = ""
    kept: bool = True


class TsiaView(BaseModel):
    state: str = Field(description="none, running, done or failed.")
    topic: str | None = None
    items: list[Finding] = Field(default_factory=list)
    ideas: list[str] = Field(default_factory=list)
    note: str | None = Field(None, description="Why it failed or is partial, in plain words.")
    runs_left_today: int
    daily_limit: int = DAILY_LIMIT
    can_run: bool = Field(description="Whether the agent is switched on.")


def _saved(run: Run) -> dict[str, Any]:
    brief = getattr(run, "brief", None)  # a caller may hand over a stand-in run with no brief
    found = brief.get(KEY) if isinstance(brief, dict) else None
    return found if isinstance(found, dict) else {}


def _used_today(settings: dict[str, Any] | None, now: datetime) -> int:
    stored = (settings or {}).get(USAGE_KEY)
    return int(stored.get("runs") or 0) if isinstance(stored, dict) and stored.get("day") == trending.day_of(now) else 0


async def _slot_ready(session: AsyncSession) -> bool:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    return slot is not None and slot.ready


async def _open_run(session: AsyncSession, run: Run) -> StudioRunRecord | None:
    return await session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SLOT, StudioRunRecord.status.in_(OPEN), StudioRunRecord.request["content_run_id"].astext == str(run.id)).limit(1))


async def view(session: AsyncSession, run: Run, now: datetime) -> TsiaView:
    saved = _saved(run)
    state = saved.get("state") if saved.get("state") in ("running", "done", "failed") else "none"
    if state == "running" and await _open_run(session, run) is None:  # the run is gone (settled elsewhere or lost): the slot must not wait for it for ever
        state = "failed"
        saved = {**saved, "reason": "TSIA research did not come back. Run it again."}
    items = [Finding(**{k: i.get(k) for k in ("title", "url", "summary", "stat", "kept") if k in i}) for i in saved.get("items") or [] if isinstance(i, dict) and i.get("url") and i.get("title")]
    row = await load_settings(session)
    return TsiaView(state=state, topic=saved.get("topic"), items=items, ideas=[str(i) for i in saved.get("ideas") or []], note=saved.get("reason") or None, runs_left_today=max(DAILY_LIMIT - _used_today(row.event_sweeps, now), 0), can_run=await _slot_ready(session))


async def start(session: AsyncSession, run: Run, topic: str | None, now: datetime) -> TsiaView:
    """One click: queue ONE Studio run of the TSIA agent for the slot's topic. The caller commits, so the dispatcher can pick it up."""
    if run.slot_state not in ("to_plan", "in_queue") or run.piece_id is not None:
        raise Conflict("This slot has already started; TSIA research is for a slot that has not been drafted yet.")
    subject = " ".join((topic or "").split())[:200] or " ".join(str((run.brief or {}).get("topic") or "").split())[:200]  # a real topic only: a paid run is never spent on the channel's name
    if not subject:
        raise Unprocessable("Type a topic on the brief first: TSIA is searched for it.")
    if not await _slot_ready(session):
        raise Unprocessable(NOT_ON)
    saved = _saved(run)
    open_run = await _open_run(session, run)
    if open_run is not None and open_run.queued_at is not None and (now - open_run.queued_at).total_seconds() < STALE_AFTER_MINUTES * 60:
        raise Conflict("TSIA research is already running for this slot.")
    row = await load_settings(session)
    used = _used_today(row.event_sweeps, now)
    if used >= DAILY_LIMIT:
        raise Conflict(f"Today's limit of {DAILY_LIMIT} TSIA runs is used. It starts again tomorrow (India time).")
    slot = await session.get(StudioJobSlotRecord, SLOT)
    session.add(StudioRunRecord(
        id=uuid.uuid4(), job_slot=SLOT, workflow_id=slot.studio_id, status="queued", section="sales", is_test=False, queued_at=now, counts={}, skipped=[],
        request={"run_type": tsia_slot.RUN_TYPE, "content_run_id": str(run.id), "topic": subject},
    ))  # fmt: skip
    kept = {i["url"] for i in saved.get("items") or [] if isinstance(i, dict) and i.get("kept") is False}
    run.brief = {**(run.brief if isinstance(run.brief, dict) else {}), KEY: {"state": "running", "topic": subject, "at": now.isoformat(timespec="seconds"), "reason": None, "items": [i for i in saved.get("items") or [] if isinstance(i, dict) and i.get("url") in kept], "ideas": []}}
    row.event_sweeps = {**(row.event_sweeps or {}), USAGE_KEY: {"day": trending.day_of(now), "runs": used + 1}}
    await session.flush()
    return await view(session, run, now)


async def keep(session: AsyncSession, run: Run, kept_urls: list[str], now: datetime) -> TsiaView:
    """Tick or untick the findings: exactly the listed addresses are kept. Only a finding already on the slot can be named (this never adds a page)."""
    if run.slot_state not in ("to_plan", "in_queue") or run.piece_id is not None:
        raise Conflict("This slot has already started; its research can't change.")
    saved = _saved(run)
    wanted = set(kept_urls)
    items = [{**i, "kept": i.get("url") in wanted} for i in saved.get("items") or [] if isinstance(i, dict)]
    run.brief = {**(run.brief if isinstance(run.brief, dict) else {}), KEY: {**saved, "items": items}}
    await session.flush()
    return await view(session, run, now)


def items(run: Run) -> list[dict[str, Any]]:
    """The KEPT findings as research items for the writer ({title, url, summary, source}); a statistic stays with the sentence that gives it, and the TSIA link stays on every item."""
    out = []
    for i in _saved(run).get("items") or []:
        if isinstance(i, dict) and i.get("kept", True) and i.get("url") and i.get("title"):
            said = " ".join(x for x in (str(i.get("summary") or ""), f"Statistic as TSIA states it: {i['stat']}." if i.get("stat") else "") if x)
            out.append({"title": " ".join(str(i["title"]).split())[:200], "url": str(i["url"]), "summary": said[:1500], "source": "TSIA research"})
    return out
