"""The Monday check: did last week's events reach the ad platforms and did the numbers line up? Per platform: events built, sent, failed or waiting, and the platform's own conversions beside the CRM's MQLs;
the budget changes approved against done; and what became of the people marketing pushed to sales. Every number says what it counts. A gap is a plain sentence naming the platform or the change, so the person who owns it can act.

Read only: it changes nothing. The platforms do not tell the CRM what they accepted or matched yet, so those two columns are blank, never zero."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals.models import StageHistoryRecord
from gtm.modules.demand_overview import spend
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.lead_scoring.models import LeadScoreHistoryRecord as History
from gtm.modules.lead_scoring.models import LeadScoreRecord as Score
from gtm.modules.marketing_budget.models import BudgetRequestRecord as Request
from gtm.modules.platform_sends import service
from gtm.modules.platform_sends.models import PlatformEventRecord as Event

IST = timedelta(hours=5, minutes=30)
WAITING_DAYS = 2  # events built but not sent for this long are a gap
TO_DO_DAYS = 3  # an approved budget change not done for this long is a gap


def week_of(today: date, monday: date | None = None) -> tuple[date, date, datetime, datetime]:
    """(Monday, Sunday, start, end): the Indian week asked for, else the last full one. start and end are UTC, end exclusive."""
    first = monday or (today - timedelta(days=today.weekday() + 7))
    first = first - timedelta(days=first.weekday())
    start = datetime.combine(first, datetime.min.time()) - IST
    return first, first + timedelta(days=6), start, start + timedelta(days=7)


def _in(when: datetime | None, start: datetime, end: datetime) -> bool:
    return when is not None and start <= when.replace(tzinfo=None) < end


async def report(session: AsyncSession, now: datetime, monday: date | None = None) -> dict[str, Any]:
    first, last, start, end = week_of((now + IST).date(), monday)
    events = list((await session.scalars(select(Event))).all())
    platforms: list[dict[str, Any]] = []
    gaps: list[dict[str, str]] = []
    exports, _, _ = await spend.ad_rows(session, first, last)
    for key, label in service.PLATFORMS.items():
        mine = [e for e in events if e.platform == key]
        built = [e for e in mine if _in(e.event_time, start, end) or (e.batch_date is not None and first <= e.batch_date <= last)]
        sent = [e for e in mine if _in(e.sent_at, start, end)]
        failed = [e for e in mine if e.status == "failed"]
        waiting = [e for e in mine if e.status in ("pending", "held") and now - e.created_at.replace(tzinfo=None) > timedelta(days=WAITING_DAYS)]
        crm_mqls = sum(1 for e in mine if e.stage == "mql" and _in(e.event_time, start, end))
        conversions = sum((r.conversions for r in exports if r.platform == key), Decimal(0)) if key in spend.SPEND_CHANNEL else None
        platforms.append({"key": key, "label": label, "connected": key in service.SENDERS, "built": len(built), "sent": len(sent), "failed": len(failed), "waiting": len(waiting), "accepted": None, "matched": None,
                          "platform_conversions": conversions, "crm_mqls": crm_mqls})  # fmt: skip
        if failed:
            gaps.append({"title": f"{label}: {len(failed)} event{'s' if len(failed) != 1 else ''} failed", "detail": "They stay in Send to platforms with the reason and Retry.", "link": f"/marketing/workflows/send-to-platforms?platform={key}"})
        if waiting:
            gaps.append({"title": f"{label}: {len(waiting)} event{'s' if len(waiting) != 1 else ''} waiting more than {WAITING_DAYS} days", "detail": "Built but not sent. Send them, or hold them back on purpose.", "link": f"/marketing/workflows/send-to-platforms?platform={key}"})
        if conversions and not crm_mqls:
            gaps.append({"title": f"{label}: reports {conversions:g} conversions, the CRM has 0 MQLs from it", "detail": "Check the click ID and UTM tags in Data health.", "link": "/marketing/workflows/data-health"})
    requests = list((await session.scalars(select(Request))).all())
    approved = [r for r in requests if _in(r.decided_at, start, end) and r.status in ("ready_to_do", "done")]
    done = [r for r in requests if _in(r.done_at, start, end)]
    stuck = [r for r in requests if r.status == "ready_to_do" and r.decided_at is not None and now - r.decided_at.replace(tzinfo=None) > timedelta(days=TO_DO_DAYS)]
    budget = {"approved": len(approved), "done": len(done), "not_done": len(stuck)}
    for r in stuck:
        gaps.append({"title": f"Budget change not done: {r.channel}, {r.month}", "detail": f"Approved, but not changed in the ad platform after {TO_DO_DAYS} days.", "link": "/marketing/workflows/budget"})
    pushed_scores = [s for s in (await session.scalars(select(Score).where(Score.pushed_at.is_not(None)))).all() if _in(s.pushed_at, start, end)]
    leads = {l.id: l for l in (await session.scalars(select(Lead).where(Lead.id.in_([s.lead_id for s in pushed_scores])))).all()} if pushed_scores else {}
    accepted = [s for s in pushed_scores if leads.get(s.lead_id) is not None and leads[s.lead_id].status == "accepted"]
    back = len([h for h in (await session.scalars(select(History).where(History.why.like("Sent back by%")))).all() if _in(h.at, start, end)])
    sqls = 0
    if leads:
        accounts = {l.account_id for l in leads.values() if l.account_id}
        if accounts:
            from gtm.modules.deals.models import DealRecord

            query = select(DealRecord.company_id).join(StageHistoryRecord, StageHistoryRecord.deal_id == DealRecord.id).where(DealRecord.company_id.in_(accounts), StageHistoryRecord.to_stage == "demo_done")
            reached = set((await service.as_sales(session, lambda: session.execute(query))).scalars().all())
            sqls = len([s for s in pushed_scores if leads.get(s.lead_id) is not None and leads[s.lead_id].account_id in reached])
    pushed = {"pushed": len(pushed_scores), "accepted": len(accepted), "sent_back": back, "reached_sql": sqls}
    if pushed_scores and not accepted and not back:
        gaps.append({"title": f"{len(pushed_scores)} pushed to sales, none accepted by an SDR", "detail": "Check the SDRs got them: Lead scoring, Pushed by marketing.", "link": "/marketing/workflows/lead-scoring"})
    return {"week_start": first.isoformat(), "week_end": last.isoformat(), "platforms": platforms, "budget": budget, "pushed": pushed, "gaps": gaps, "checked_at": now.isoformat(timespec="seconds")}
