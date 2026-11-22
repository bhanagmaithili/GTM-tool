"""GET /ai-answers: the week's numbers (BeaconTrack totals kept as metric values), the gaps (open findings of the AI answers audit), the pages published, the monitor's runs and the one line that says why something is empty. Reads only; no per-prompt answers exist in the CRM, so there are no gaps until the monitor's findings arrive."""
from __future__ import annotations

import re
from datetime import date, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_organic import common, refusals, run_gate
from gtm.modules.marketing_organic.schemas import AiAnswersOut, BannerOut, Citations, GapOut, PublishedOut, TrendPoint
from gtm.modules.marketing_plan import audits_run
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tool_sync.models import ToolConnection
from gtm.platform.identity import UserRecord

KEY = "ai_answers"
ENGINE_NAMES = {"chatgpt": "ChatGPT", "claude": "Claude", "google_ai_overviews": "Google AI Overviews"}
ENGINE_LINE = re.compile(r"engine:\s*([^.\n]+)", re.I)
INSTEAD_LINE = re.compile(r"cited instead:\s*([^\n]+)", re.I)


def _engine_of(key: str) -> str | None:
    """The engine group of a stored key 'aeo_<engine>_citations' (the engine name as BeaconTrack spells it: google_ai_overviews, google_aio, google_ai_overview ...)."""
    slug = key.removeprefix("aeo_").removesuffix("_citations")
    return "chatgpt" if slug.startswith(("chatgpt", "openai")) else "claude" if slug.startswith("claude") else "google_aio" if slug.startswith("google") else None


async def _numbers(session: AsyncSession) -> tuple[date | None, datetime | None, Citations, list[TrendPoint], float | None, int | None]:
    """Each engine's citations come from ITS OWN latest week (an engine read for fewer weeks is not 'not read yet'); week_of is the newest week of any engine."""
    rows = (await session.scalars(select(MetricValueRecord).where(or_(MetricValueRecord.metric_key.like("aeo\\_%\\_citations", escape="\\"), MetricValueRecord.metric_key.in_(("aeo_prompts_tracked", "beacontrack_mention_rate_all")))).order_by(MetricValueRecord.as_of.desc(), MetricValueRecord.created_at.desc()))).all()
    by_engine: dict[str, dict[date, float]] = {}
    latest: dict[str, float] = {}
    read_at: datetime | None = None
    for r in rows:
        read_at = max(read_at, r.created_at) if read_at else r.created_at
        engine = _engine_of(r.metric_key)
        if engine:
            by_engine.setdefault(engine, {}).setdefault(r.as_of.date(), float(r.value))
        else:
            latest.setdefault(r.metric_key, float(r.value))
    weeks = sorted({w for v in by_engine.values() for w in v})
    week = weeks[-1] if weeks else None
    cites = Citations(**{e: int(v[max(v)]) for e, v in by_engine.items()})
    trend = [TrendPoint(week=w, **{e: int(v[w]) for e, v in by_engine.items() if w in v}) for w in weeks[-8:]]
    rate = round(latest["beacontrack_mention_rate_all"], 1) if "beacontrack_mention_rate_all" in latest else None
    prompts = int(latest["aeo_prompts_tracked"]) if "aeo_prompts_tracked" in latest else None
    return week, read_at, cites, trend, rate, prompts


def _gap(f: FindingRecord, who: dict) -> GapOut:
    meta = f.meta or {}
    said = ENGINE_LINE.search(f.detail or "")
    engine = meta.get("engine") or (said.group(1).strip() if said else "") or (f.channel or "")
    instead = meta.get("cited_instead")
    if not isinstance(instead, list):
        found = INSTEAD_LINE.search(f.detail or "")
        instead = [x.strip() for x in (found.group(1).strip().rstrip(".").split(",") if found else []) if x.strip()]
    slot = common.person_id(meta.get("slot_id"))
    when = date.fromisoformat(meta["slot_date"]) if isinstance(meta.get("slot_date"), str) else None
    status = "ignored" if f.status == "dismissed" else "in_plan" if slot else "open"
    weeks = max(1, (f.last_seen_at.date() - f.first_seen_at.date()).days // 7 + 1)
    return GapOut(id=f.id, prompt=f.title, engine=engine, cited_instead=[str(x) for x in instead], seen_weeks=weeks, status=status, slot_id=slot, slot_date=when, slot_url=f"/marketing/content/plan?slot={slot}" if slot else None, ignored_by=who.get(f.closed_by_id) if status == "ignored" else None)  # type: ignore[arg-type]


async def _published(session: AsyncSession, channel_name: str | None) -> list[PublishedOut]:
    if not channel_name:
        return []
    rows = (await session.scalars(select(Piece).where(Piece.channel == channel_name, Piece.status == "posted").order_by(Piece.posted_at.desc().nullslast()).limit(50))).all()
    gaps = {f.id: f.title for f in await session.scalars(select(FindingRecord).where(FindingRecord.id.in_([p.finding_id for p in rows if p.finding_id])))} if rows else {}  # the question a page answers is its gap's prompt
    return [PublishedOut(piece_id=p.id, title=p.title, question=gaps.get(p.finding_id), published_on=common.ist_day(p.posted_at), gap_id=p.finding_id, tracked=bool(p.posted_url or p.link)) for p in rows]


def _competitors(setup: dict) -> list:
    """The channel's 'Competitors tracked' (setup page, section AI-answers tracking: text, separated by commas or new lines)."""
    block = (setup.get("sections") or {}).get("AI-answers tracking") or {}
    found = block.get("competitors") if isinstance(block, dict) else None
    return [c.strip() for c in (found if isinstance(found, list) else str(found or "").replace("\n", ",").split(",")) if str(c).strip()]


async def _banner(session: AsyncSession, audit: AuditRecord | None, runs: list, week: date | None, setup: dict) -> BannerOut | None:
    off = await run_gate.switch_refusal(session, "ai")  # a switch that is off is said first, in the words the run would be refused with
    if off:
        return BannerOut(kind="bad", text=off)
    bt = await session.get(ToolConnection, "beacontrack")
    if bt is None or not bt.enabled:
        return BannerOut(kind="bad", text=refusals.NO_BEACONTRACK)
    if not _competitors(setup):
        return BannerOut(kind="warn", text=refusals.NO_COMPETITORS)
    if not runs:
        return BannerOut(kind="info", text=refusals.NEVER_RAN)
    said = runs[0].message
    if said.startswith(("Needs input:", "Monitor not run:", "Gaps cannot be found:")):  # the monitor's own refusal, saved on the run in the mock's words: shown as it is
        return BannerOut(kind="warn" if said.startswith("Gaps") else "bad", text=said)
    if runs[0].status == "needs_input":
        return BannerOut(kind="bad", text=refusals.needs_input(said.removeprefix("Missing required").strip(" :.") or "an input was missing"))
    if week is None:
        return BannerOut(kind="warn", text=refusals.no_answers(common.day_of(bt.last_period) or date.today()))
    return None


async def read(session: AsyncSession) -> AiAnswersOut:
    channel = await common.channel_of(session, common.AI_TYPE)
    audit = await common.audit_of(session, KEY)
    await audits_run.expire(session)
    week, read_at, cites, trend, rate, prompts = await _numbers(session)
    bt = await session.get(ToolConnection, "beacontrack")
    if bt is not None and bt.last_synced_at is not None:
        read_at = bt.last_synced_at.replace(tzinfo=None)  # when the CRM last read BeaconTrack (the sync's own time)
    runs = await common.runs_of(session, [audit] if audit else [])
    findings = (await session.scalars(select(FindingRecord).where(FindingRecord.audit_id == audit.id, FindingRecord.status.in_(("open", "dismissed"))).order_by(FindingRecord.first_seen_at.desc()))).all() if audit else []
    who = {u.id: u.name for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_({f.closed_by_id for f in findings if f.closed_by_id})))} if findings else {}
    on = bool(audit and audit.enabled and await audits_run.enabled(session))
    return AiAnswersOut(channel_id=channel.id if channel else None, week_of=week, last_read_at=read_at, next_read=common.next_monday(read_at.date()) if read_at else (common.day_of(common.next_run(audit)) if on else None), prompts_tracked=prompts, citations=cites, mention_rate=rate, trend=trend,
                        gaps=[_gap(f, who) for f in findings], published=await _published(session, channel.name if channel else None), runs=runs, banner=await _banner(session, audit, runs, week, channel.setup if channel else {}))
