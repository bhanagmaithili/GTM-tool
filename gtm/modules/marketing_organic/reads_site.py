"""GET /site-audit: the findings of the site audit and the website sanity check, the stats, the runs, Search Console's real counts. Reads only. 'Show findings at least' hides a lower finding from the list (kept, no task) and says how many."""
from __future__ import annotations

from datetime import date

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.google_sync.models import GoogleSyncSettings
from gtm.modules.marketing_organic import common, refusals, run_gate
from gtm.modules.marketing_organic.schemas import BannerOut, FindingOut, SearchConsoleOut, SiteAuditOut, StatsOut
from gtm.modules.marketing_plan import audits_run, findings as findings_mod
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tasks.repo import tasks

KEYS = ("site", "website_sanity")  # the audit and the check that run weekly on the site; findings of both are shown
RANK = {"low": 0, "medium": 1, "high": 2}


def threshold_of(setup: dict) -> str:
    block = (setup.get("sections") or {}).get("Audit") or {}  # the channel setup page: section Audit, field 'Show findings at least' (min_severity: low | medium | high)
    value = str(block.get("min_severity") or "medium").lower() if isinstance(block, dict) else "medium"
    return value if value in RANK else "medium"


def page_of(ref: str | None) -> str | None:
    page = findings_mod.page_of(ref)
    return page[1] if page else (ref or None)


async def _due(session: AsyncSession, rows: list[FindingRecord]) -> dict:
    ids = {f.task_id for f in rows if f.task_id}
    return {r.id: r.due_at for r in (await session.execute(select(tasks.c.id, tasks.c.due_at).where(tasks.c.id.in_(ids)))).all()} if ids else {}


async def _pieces(session: AsyncSession, rows: list[FindingRecord]) -> dict:
    """The Website fix each finding already has: the open one, else one a person marked posted (never a fix the audit itself closed); the same rule as site_fix.any_piece, in ONE query for all findings: finding id -> piece id."""
    ids = [f.id for f in rows]
    if not ids:
        return {}
    by_audit = exists().where(Event.piece_id == Piece.id, Event.kind == "resolved_by_audit")
    found = await session.execute(select(Piece.finding_id, Piece.id, Piece.status, Piece.created_at).where(Piece.finding_id.in_(ids), Piece.kind == "site_fix", or_(Piece.status != "posted", ~by_audit)))
    best: dict = {}
    for finding, piece, status, made in found:
        rank = (status != "posted", made)  # open beats posted, then the newest
        if finding not in best or rank > best[finding][0]:
            best[finding] = (rank, piece)
    return {finding: piece for finding, (_, piece) in best.items()}


def _row(f: FindingRecord, due: dict, floor: int, pieces: dict | None = None) -> FindingOut:
    when = due.get(f.task_id)
    piece = (pieces or {}).get(f.id)
    note = refusals.fixed_check(common.ist_day(f.closed_at) or date.today()) if f.status == "fixed" and f.flagged else ((f.meta or {}).get("note") if f.status == "open" else None)
    return FindingOut(id=f.id, severity=f.severity if f.severity in RANK else "medium", page=page_of(f.asset_ref), detail=f.detail or f.title, first_seen=f.first_seen_at.date(), status=f.status, flag="please_check" if f.status == "fixed" and f.flagged else None,  # type: ignore[arg-type]
                      piece_id=piece, piece_url=f"/marketing/pieces/{piece}" if piece else None, task_id=f.task_id, task_url=f"/marketing/my-day?tab=my_day&task={f.task_id}" if f.task_id else None, fixed_on=common.ist_day(f.closed_at) if f.status == "fixed" else None, task_due=common.day_of(when), hidden_below_threshold=RANK.get(f.severity, 1) < floor and f.status == "open", note=note)


async def _search_console(session: AsyncSession) -> SearchConsoleOut:
    settings = await session.get(GoogleSyncSettings, 1)
    weeks = await session.scalar(select(func.count(func.distinct(MetricValueRecord.as_of))).where(MetricValueRecord.metric_key == "search_console_clicks")) or 0
    last = await session.scalar(select(func.max(MetricValueRecord.as_of)).where(MetricValueRecord.metric_key == "search_console_clicks"))
    return SearchConsoleOut(property=settings.gsc_site if settings and settings.enabled else None, last_read=common.day_of(settings.last_synced_at) if settings and settings.last_synced_at else None, last_week=common.day_of(last), weeks_stored=int(weeks), unmatched_pages=None)  # no source stores it: never a made-up number


async def read(session: AsyncSession) -> SiteAuditOut:
    channel = await common.channel_of(session, common.AUDIT_TYPE)
    audits = [a for a in (await session.scalars(select(AuditRecord).where(AuditRecord.key.in_(KEYS)))).all()]
    await audits_run.expire(session)
    floor = RANK[threshold_of(channel.setup if channel else {})]
    rows = (await session.scalars(select(FindingRecord).where(FindingRecord.audit_id.in_([a.id for a in audits]), FindingRecord.status.in_(("open", "fixed"))).order_by(FindingRecord.first_seen_at.desc()))).all() if audits else []
    due = await _due(session, list(rows))
    pieces = await _pieces(session, list(rows))
    items = [_row(f, due, floor, pieces) for f in rows]
    opened = [i for i in items if i.status == "open"]
    runs = await common.runs_of(session, audits)
    site = next((a for a in audits if a.key == "site"), None)
    stats = StatsOut(open=len(opened), high=sum(i.severity == "high" for i in opened), medium=sum(i.severity == "medium" for i in opened), low=sum(i.severity == "low" for i in opened), fixed_since=sum(i.status == "fixed" and i.flag == "please_check" for i in items))
    hidden = sum(i.hidden_below_threshold for i in items)
    banner = None
    off = await run_gate.switch_refusal(session, "site")  # the whole-site switch, then the audit's own: the words the run is refused with
    if off:
        banner = BannerOut(kind="bad", text=off)
    elif runs and runs[0].status == "needs_input":
        banner = BannerOut(kind="bad", text=refusals.needs_input(runs[0].message.split(":", 1)[-1].strip(" .") or "an input was missing"))
    return SiteAuditOut(channel_id=channel.id if channel else None, threshold=threshold_of(channel.setup if channel else {}), next_run=common.next_run(site) if await audits_run.enabled(session) else None, stats=stats, findings=items, hidden_count=hidden, runs=runs, search_console=await _search_console(session), banner=banner)
