"""Demand gen Overview: the funnel (leads, MQLs, SQLs, opportunities, closed won), who brought them (the MQL channel split), the score bands, spend against budget and cost per MQL, read from what the CRM already holds. It writes nothing.

How it counts (the Demand gen flow document): each stage counts the people who ENTERED it in the period, by the time of the stage change in IST. MQL is the first time a person was Ready for SDR or Hot, or was pushed to sales, and never one the scoring later undid;
SQL is Demo done, Opportunity is POC agreed and Closed won is the deal won, taken from the account's deals once, for the account's first person to arrive. A person is placed in one channel by their first touch. Every lead is counted as marketing-sourced until the CRM can tell a Sales-sourced person apart.
Spend comes from the ad exports people upload (LinkedIn and Reddit) and is US dollars only: a currency is never added to another. Cost per MQL divides the spend by the MQLs of the channels that HAVE spend, so organic MQLs never make a paid channel look cheaper."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.lead_scoring import engine, review
from gtm.modules.lead_scoring import service as scoring
from gtm.modules.lead_scoring.models import LeadScoreRecord as Score
from gtm.modules.demand_overview.spend import ad_rows
from gtm.modules.marketing_budget.models import BudgetLineRecord as Line
from gtm.modules.marketing_budget.models import BudgetPlanRecord as Plan
from gtm.modules.platform_sends.models import PlatformEventRecord as SendEvent
from gtm.modules.platform_sends.service import DEAL_STAGE, FIXED, as_sales
from gtm.modules.sourcing.settings import load as load_settings

IST = timedelta(hours=5, minutes=30)
TARGETS_KEY = "demand_gen_targets"
TARGETS = {"fiscal_year": "FY26-27", "mqls": 1485, "pipeline_usd": 15_900_000, "closed_won": 32}  # the plan figures of the Demand gen flow document: confirm they are still current
GROUPS = ["Paid", "Review sites", "Events", "Email", "Organic social", "Organic search", "AI answers", "PR", "Referral", "Direct", "Other", "Unplaced"]
LOOKBACK_DAYS = 400  # leads older than this are not read (their stages in the period are rare, and every lead read costs a lookup)
OTHER_BELOW = 0.05  # a slice under 5% of the total is grouped as Other
METRICS = ("leads", "mqls", "sqls")


def period_of(days: int, now: datetime) -> tuple[date, date, datetime, datetime]:
    """(first day, last day, from, to) in IST days, with the bounds as UTC for the stored times."""
    last = (now + IST).date()
    first = last - timedelta(days=days - 1)
    return first, last, datetime.combine(first, datetime.min.time()) - IST, datetime.combine(last + timedelta(days=1), datetime.min.time()) - IST


def _naive(when: datetime | None) -> datetime | None:
    return when.astimezone(UTC).replace(tzinfo=None) if when is not None and when.tzinfo else when


def _in(when: datetime | None, start: datetime, end: datetime) -> bool:
    return when is not None and start <= when < end


async def targets(session: AsyncSession) -> dict[str, Any]:
    saved = ((await load_settings(session)).event_sweeps or {}).get(TARGETS_KEY)
    return {**TARGETS, **{k: v for k, v in (saved or {}).items() if k in TARGETS and type(v) is type(TARGETS[k])}} if isinstance(saved, dict) else dict(TARGETS)


async def save_targets(session: AsyncSession, values: dict[str, Any]) -> dict[str, Any]:
    row = await load_settings(session)
    kept = row.event_sweeps or {}
    row.event_sweeps = {**kept, TARGETS_KEY: {**(kept.get(TARGETS_KEY) if isinstance(kept.get(TARGETS_KEY), dict) else {}), **values}}
    await session.flush()
    return await targets(session)


async def _history(session: AsyncSession, account_ids: set[uuid.UUID]) -> dict[uuid.UUID, dict[str, tuple[datetime, Decimal]]]:
    """{account: {stage: (first time, value)}}: the first time any of the account's deals reached Demo done, POC agreed or Closed won."""
    out: dict[uuid.UUID, dict[str, tuple[datetime, Decimal]]] = defaultdict(dict)
    if not account_ids:
        return out
    query = (select(DealRecord.company_id, StageHistoryRecord.to_stage, StageHistoryRecord.changed_at, DealRecord.value).join(DealRecord, DealRecord.id == StageHistoryRecord.deal_id)
             .where(DealRecord.company_id.in_(account_ids), StageHistoryRecord.to_stage.in_(tuple(DEAL_STAGE))).order_by(StageHistoryRecord.changed_at))
    rows = (await as_sales(session, lambda: session.execute(query))).all()
    for company, to_stage, when, value in rows:
        stage = DEAL_STAGE[to_stage]
        out[company].setdefault(stage, (_naive(when), FIXED.get(stage, Decimal(value or 0))))  # type: ignore[arg-type]
    return out


def stages_of(lead: Lead, score: Score | None, account: dict[str, tuple[datetime, Decimal]] | None, first_of_account: bool) -> dict[str, tuple[datetime, Decimal]]:
    """{stage: (when, value)} this person reached. MQL is theirs; the deal stages belong to the account's first person only."""
    out: dict[str, tuple[datetime, Decimal]] = {"leads": (_naive(lead.received_at), Decimal(0))}  # type: ignore[dict-item]
    sales_sourced = (lead.attribution or {}).get("sourced_by") == "sales"  # an SDR or AE email the person acted on first: reported apart, never in the MQL total
    if score is not None and score.band != engine.OUT and (score.ready_at or score.pushed_at) and not sales_sourced:
        out["mql"] = (min(t for t in (score.ready_at, score.pushed_at) if t is not None), FIXED["mql"])
    if first_of_account and account:
        out.update(account)
    return out


async def _spend(session: AsyncSession, start: date, end: date) -> tuple[dict[str, Decimal], list[str], datetime | None]:
    """({channel: USD spend in the period}, currencies that were left out, when the newest upload was made). Overlapping uploads count once; a row covering a range is spread over its days (see spend.py)."""
    rows, skipped, newest = await ad_rows(session, start, end)
    total: dict[str, Decimal] = defaultdict(Decimal)
    for r in rows:
        total[r.channel] += r.spend
    return {k: v.quantize(Decimal("0.01")) for k, v in total.items()}, skipped, newest


async def staged_people(session: AsyncSession, now: datetime) -> tuple[list[Lead], dict[uuid.UUID, Score], dict, list[tuple[Lead, dict[str, tuple[datetime, Decimal]]]]]:
    """Every real lead of the lookback window with the stages it reached, oldest first. The account's deal stages go to its first person only."""
    leads = list((await session.scalars(select(Lead).where(Lead.is_test.is_(False), Lead.received_at >= now.replace(tzinfo=UTC) - timedelta(days=LOOKBACK_DAYS)).order_by(Lead.received_at))).all())
    scores = {s.lead_id: s for s in (await session.scalars(select(Score))).all()}
    history = await _history(session, {l.account_id for l in leads if l.account_id})
    seen: set[uuid.UUID] = set()
    staged = []
    for lead in leads:
        is_first = lead.account_id is None or lead.account_id not in seen
        if lead.account_id is not None:
            seen.add(lead.account_id)
        staged.append((lead, stages_of(lead, scores.get(lead.id), history.get(lead.account_id) if lead.account_id else None, is_first)))
    return leads, scores, history, staged


async def build(session: AsyncSession, now: datetime, days: int, band: str | None = None) -> dict[str, Any]:
    first, last, start, end = period_of(days, now)
    leads, scores, history, staged = await staged_people(session, now)
    by: dict[tuple[str, str], dict[str, Any]] = {}
    mql_accounts: set[uuid.UUID] = set()
    for lead, stages in staged:
        a = lead.attribution or {}
        channel, group = a.get("touch_channel") or "Unplaced", a.get("touch_group") or "Unplaced"
        row = by.setdefault((group, channel), {"group": group, "channel": channel, "leads": 0, "mqls": 0, "sqls": 0, "opportunities": 0, "closed_won": 0, "pipeline_usd": Decimal(0), "won_usd": Decimal(0)})
        for stage, (when, value) in stages.items():
            if not _in(when, start, end):
                continue
            key = {"leads": "leads", "mql": "mqls", "sql": "sqls", "opportunity": "opportunities", "closed_won": "closed_won"}[stage]
            row[key] += 1
            if stage == "opportunity":
                row["pipeline_usd"] += value
            if stage == "closed_won":
                row["won_usd"] += value
            if stage == "mql" and lead.account_id:
                mql_accounts.add(lead.account_id)
    spend, skipped, as_of = await _spend(session, first, last)
    months = {(first + timedelta(days=i)).strftime("%Y-%m") for i in range(days)}
    budget: dict[str, Decimal] = defaultdict(Decimal)
    for line in (await session.scalars(select(Line).where(Line.month.in_(months)))).all():
        budget[line.channel] += line.amount
    rows = []
    for (group, channel), r in by.items():
        spent = spend.get(channel)
        rows.append({**r, "pipeline_usd": r["pipeline_usd"], "spend": spent, "budget": budget.get(channel), "cost_per_lead": _div(spent, r["leads"]), "cost_per_mql": _div(spent, r["mqls"]), "cost_per_sql": _div(spent, r["sqls"])})
    for channel, spent in spend.items():  # a channel with spend and no leads still shows, so the money is never hidden
        if not any(r["channel"] == channel for r in rows):
            rows.append({"group": "Paid", "channel": channel, "leads": 0, "mqls": 0, "sqls": 0, "opportunities": 0, "closed_won": 0, "pipeline_usd": Decimal(0), "won_usd": Decimal(0), "spend": spent, "budget": budget.get(channel), "cost_per_lead": None, "cost_per_mql": None, "cost_per_sql": None})
    grouped = []
    for g in GROUPS:
        members = sorted((r for r in rows if r["group"] == g), key=lambda r: -r["mqls"])
        if not members:
            continue
        sub = {k: sum((m[k] for m in members), Decimal(0) if k in ("pipeline_usd", "won_usd") else 0) for k in ("leads", "mqls", "sqls", "opportunities", "closed_won", "pipeline_usd", "won_usd")}
        spent = sum((m["spend"] for m in members if m["spend"] is not None), Decimal(0)) if any(m["spend"] is not None for m in members) else None
        grouped.append({"group": g, "rows": members, "subtotal": {**sub, "spend": spent, "cost_per_mql": _div(spent, sum(m["mqls"] for m in members if m["spend"] is not None))}})
    totals = {k: sum(r[k] for r in rows) for k in ("leads", "mqls", "sqls", "opportunities", "closed_won")}
    pipeline = sum((r["pipeline_usd"] for r in rows), Decimal(0))
    paid_spend = sum(spend.values(), Decimal(0)) if spend else None
    with_spend_mqls = sum(r["mqls"] for r in rows if r["spend"] is not None)
    return {
        "period": {"start": first, "end": last, "days": days},
        "funnel": {**totals, "mql_accounts": len(mql_accounts), "pipeline_usd": pipeline},
        "targets": await targets(session), "fiscal_year": await _fiscal_year(session, leads, scores, history, now),
        "split": {m: _split([(r["channel"], r["group"], r[{"leads": "leads", "mqls": "mqls", "sqls": "sqls"}[m]]) for r in rows]) for m in METRICS},
        "bands": await _bands(session, leads, scores, start, end),
        "groups": grouped,
        "spend": {"total": paid_spend, "cost_per_mql": _div(paid_spend, with_spend_mqls), "left_out_currencies": skipped, "source": "Uploaded ad exports (LinkedIn and Reddit)", "as_of": as_of},
        "handoff": await _handoff(session, leads, scores, band),
        "alerts": await _alerts(session, leads, now),
    }


def _div(amount: Decimal | None, count: int) -> Decimal | None:
    return (amount / count).quantize(Decimal("0.01")) if amount is not None and count else None


def _split(parts: list[tuple[str, str, int]]) -> list[dict[str, Any]]:
    """One slice per channel; a channel under 5% of the total joins Other, which lists them. Empty channels are left out."""
    total = sum(c for _, _, c in parts)
    big = sorted(((n, g, c) for n, g, c in parts if c and c / total >= OTHER_BELOW), key=lambda p: -p[2])
    small = [(n, g, c) for n, g, c in parts if c and c / total < OTHER_BELOW]
    out = [{"channel": n, "group": g, "count": c, "pct": round(100 * c / total, 1), "members": []} for n, g, c in big]
    if small:
        count = sum(c for _, _, c in small)
        out.append({"channel": "Other", "group": "Other", "count": count, "pct": round(100 * count / total, 1), "members": [{"channel": n, "count": c} for n, _, c in sorted(small, key=lambda p: -p[2])]})
    return out


async def _fiscal_year(session: AsyncSession, leads: list[Lead], scores: dict[uuid.UUID, Score], history: dict, now: datetime) -> dict[str, Any]:
    """The year to date against the plan: MQLs, pipeline and closed won since the year began (the budget plan's start month, else April)."""
    plan = await session.scalar(select(Plan).order_by(Plan.fiscal_year.desc()))
    start_month = plan.start_month if plan else 4
    today = now.date()
    first_year = today.year if today.month >= start_month else today.year - 1
    start = datetime(first_year, start_month, 1) - IST
    seen: set[uuid.UUID] = set()
    out = {"mqls": 0, "pipeline_usd": Decimal(0), "closed_won": 0}
    for lead in leads:
        is_first = lead.account_id is None or lead.account_id not in seen
        if lead.account_id is not None:
            seen.add(lead.account_id)
        stages = stages_of(lead, scores.get(lead.id), history.get(lead.account_id) if lead.account_id else None, is_first)
        for stage, (when, value) in stages.items():
            if when is None or when < start or when >= now:
                continue
            if stage == "mql":
                out["mqls"] += 1
            elif stage == "opportunity":
                out["pipeline_usd"] += value
            elif stage == "closed_won":
                out["closed_won"] += 1
    return {**out, "since": start.date()}


async def _bands(session: AsyncSession, leads: list[Lead], scores: dict[uuid.UUID, Score], start: datetime, end: datetime) -> list[dict[str, Any]]:
    """People who arrived in the period, by band. Pushed by marketing counts the pushes made in the period, a separate count that overlaps the MQL one."""
    counts = {"hot": 0, "ready_for_sdr": 0, "p1_nurture": 0, "p2_low_priority": 0, "disqualified": 0}
    pushed = 0
    for lead in leads:
        s = scores.get(lead.id)
        if s is None:
            continue
        if _in(_naive(lead.received_at), start, end):
            counts[scoring.shown_band(s)] += 1
        if s.pushed_at and _in(s.pushed_at, start, end):
            pushed += 1
    labels = [("hot", "Hot MQL"), ("ready_for_sdr", "MQL"), ("p1_nurture", "Nurture"), ("p2_low_priority", "Low priority"), ("disqualified", "Not a fit")]
    return [{"key": k, "label": label, "count": counts[k]} for k, label in labels] + [{"key": "pushed", "label": "Pushed by marketing", "count": pushed}]


async def _handoff(session: AsyncSession, leads: list[Lead], scores: dict[uuid.UUID, Score], band: str | None) -> list[dict[str, Any]]:
    """Hot and Ready people, newest MQL first, each with its band and whether marketing pushed them; filtered by band when asked. The first 50."""
    out = []
    for lead in leads:
        s = scores.get(lead.id)
        if s is None or s.band == engine.OUT:
            continue
        shown = scoring.shown_band(s)
        if shown not in (engine.HOT, engine.READY) or (band and band != shown):
            continue
        out.append({"lead_id": lead.id, "name": " ".join(x for x in (lead.first_name, lead.last_name) if x) or lead.email or "Unknown", "company": lead.company_name, "channel": (lead.attribution or {}).get("touch_channel"),
                    "band": shown, "pushed": s.pushed_at is not None, "combined": s.combined, "since": s.pushed_at or s.ready_at, "assigned": lead.assigned_to_id is not None})
    return sorted(out, key=lambda r: r["since"] or datetime.min, reverse=True)[:50]


async def _alerts(session: AsyncSession, leads: list[Lead], now: datetime) -> list[dict[str, Any]]:
    cutoff = now.replace(tzinfo=UTC) - timedelta(hours=24)
    unplaced = sum(1 for l in leads if not (l.attribution or {}).get("touch_channel") and l.received_at <= cutoff and l.received_at >= now.replace(tzinfo=UTC) - timedelta(days=30))
    to_send = int(await session.scalar(select(func.count()).select_from(SendEvent).where(SendEvent.status.in_(("pending", "failed")))) or 0)
    waiting = len(await review.waiting(session))
    found = [("not_a_fit", "Not a fit, to review", waiting, "/marketing/workflows/lead-scoring"), ("events", "Events ready to send", to_send, "/marketing/workflows/send-to-platforms"), ("no_touch", "No first touch after 24 h (last 30 days)", unplaced, "/marketing/workflows/data-health")]
    return [{"key": k, "title": t, "count": c, "to": to} for k, t, c, to in found if c]
