"""Marketing Inbound's numbers: the cohort funnel, hand-off, channels, and the pipeline marketing sourced."""
from __future__ import annotations

import math
import statistics
import uuid
from collections import defaultdict

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.marketing import cohort
from gtm.modules.marketing.cohort import Lead
from gtm.modules.marketing.schemas import AttributionRow, ChannelRow, MarketingAttribution, DealAccount, FunnelStep, LiveDeal, MarketingAccount, MarketingDeal, MarketingSummary, PickupCounts, StageTile
from gtm.modules.marketing.tables import assets, companies, deals, milestones
from gtm.modules.marketing.vocabulary import PICKUP_WINDOW, PIPELINE_STAGES, STEPS
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

MAX_ROWS = 500

# Whether a lead reached each funnel step.
REACHED = {
    "added": lambda lead: True,
    "assigned": lambda lead: lead.assigned,
    "touched": lambda lead: lead.first_touch_at is not None,
    "demo_scheduled": lambda lead: lead.demo_scheduled,
    "demo_done": lambda lead: lead.demo_done,
    "closed_won": lambda lead: lead.won,
}


def _pct(count: int, of: int) -> float | None:
    return round(100.0 * count / of, 1) if of else None


def _counts(group: list[Lead]) -> dict[str, int]:
    return {key: sum(1 for lead in group if REACHED[key](lead)) for key, _ in STEPS}


def _channel_row(value: str, label: str, group: list[Lead]) -> ChannelRow:
    counts = _counts(group)
    return ChannelRow(value=value, label=label, **counts, to_demo_pct=_pct(counts["demo_scheduled"], counts["added"]))


NOT_TRACKED = "Not tracked"


def _p90(values: list[float]) -> float:
    """Nearest-rank 90th percentile."""
    ordered = sorted(values)
    return ordered[max(math.ceil(0.9 * len(ordered)) - 1, 0)]


def _attribution_row(value: str, label: str, group: list[Lead]) -> AttributionRow:
    counts = _counts(group)
    waits = [lead.hours_to_first_touch for lead in group if lead.hours_to_first_touch is not None]
    return AttributionRow(
        value=value, label=label, leads=counts["added"], assigned=counts["assigned"], first_touch=counts["touched"],
        demos=counts["demo_scheduled"], meetings=sum(1 for lead in group if lead.meeting), converted=counts["closed_won"],
        ttft_median_hours=round(statistics.median(waits), 1) if waits else None, ttft_p90_hours=round(_p90(waits), 1) if waits else None,
    )  # fmt: skip


def _utm(lead: Lead, key: str) -> str:
    value = lead.attribution.get(key) if isinstance(lead.attribution, dict) else None
    return value.strip() if isinstance(value, str) else ""


async def _asset_titles(session: AsyncSession) -> tuple[dict[str, str], dict[str, str]]:
    """Asset titles by id, and ids by key (a lead may carry either; both resolve to one group)."""
    rows = (await session.execute(select(assets.c.id, assets.c.asset_key, assets.c.title))).all()
    return {str(row.id): row.title for row in rows}, {row.asset_key.lower(): str(row.id) for row in rows}


def _asset_group(lead: Lead, by_id: dict[str, str], by_key: dict[str, str]) -> tuple[str, str]:
    """(group value, label): the asset's id when it resolves, else its key as sent; ("", "") when the lead has none."""
    attribution = lead.attribution if isinstance(lead.attribution, dict) else {}
    asset_id = str(attribution.get("asset_id") or "").strip()
    key = str(attribution.get("asset") or "").strip()
    asset_id = asset_id if asset_id in by_id else by_key.get(key.lower(), "")
    if asset_id:
        return asset_id, by_id[asset_id]
    return (key.lower(), key) if key else ("", "")


async def attribution(session: AsyncSession, days: int, by: str) -> MarketingAttribution:
    """The cohort grouped by one UTM field of the lead's first touch, or by the asset it came through; leads without it are the "Not tracked" row, so totals equal the funnel."""
    key = f"utm_{by}"
    groups: dict[str, list[Lead]] = defaultdict(list)
    names: dict[str, str] = {}
    by_id, by_key = await _asset_titles(session) if by == "asset" else ({}, {})
    for lead in await cohort.leads(session, days):
        if by == "asset":
            value, label = _asset_group(lead, by_id, by_key)
            groups[value].append(lead)
            names.setdefault(value, label)
            continue
        raw = _utm(lead, key)
        groups[raw.lower()].append(lead)
        names.setdefault(raw.lower(), raw)
    rows = sorted(
        (_attribution_row(value, names[value] or NOT_TRACKED, group) for value, group in groups.items() if value),
        key=lambda row: (-row.leads, row.label.lower()),
    )
    if "" in groups:
        rows.append(_attribution_row("", NOT_TRACKED, groups[""]))
    return MarketingAttribution(days=days, by=by, rows=rows)  # type: ignore[arg-type]


def _pipeline_stmt(days: int, keys: list[str]):
    m, d, c = milestones, deals, companies
    stmt = (
        select(m.c.milestone_key, m.c.first_reached_at, d.c.id, d.c.name, d.c.value, d.c.currency_code, d.c.close_date_est,
               d.c.meeting_booked_with, d.c.assigned_to_id, c.c.id.label("account_id"), c.c.name.label("account_name"),
               c.c.events, c.c.sdr_id, d.c.marketing_attribution)
        .select_from(m.join(d, m.c.deal_id == d.c.id).outerjoin(c, d.c.company_id == c.c.id))
        .where(m.c.milestone_key.in_(keys), d.c.pipeline_type == "deal", d.c.deleted_at.is_(None), cohort.marketing_deal(d))
    )  # fmt: skip
    if (cutoff := cohort.since(days)) is not None:
        stmt = stmt.where(m.c.first_reached_at >= cutoff)
    return stmt


async def summary(session: AsyncSession, days: int) -> MarketingSummary:
    leads = await cohort.leads(session, days)
    now = utc_now_naive()
    totals = _counts(leads)
    funnel: list[FunnelStep] = []
    for index, (key, label) in enumerate(STEPS):
        previous = totals[STEPS[index - 1][0]] if index else None
        funnel.append(
            FunnelStep(
                key=key, label=label, count=totals[key], pct_of_previous=_pct(totals[key], previous) if previous is not None else None,
                pct_of_added=_pct(totals[key], totals["added"]) if index else None,
            )  # fmt: skip
        )
    states = [lead.pickup(now) for lead in leads]
    waits = [(lead.first_touch_at - lead.added_at).total_seconds() / 3600 for lead in leads if lead.first_touch_at]

    label = await cohort.channel_labels(session)
    by_channel: dict[str, list[Lead]] = defaultdict(list)
    for lead in leads:
        by_channel[lead.channel].append(lead)
    channels = sorted((_channel_row(value, label(value), group) for value, group in by_channel.items()), key=lambda row: (-row.added, row.label.lower()))

    stage_rows = (await session.execute(_pipeline_counts(days))).all()
    counts = {key: int(count) for key, count, _ in stage_rows}
    won_value = sum(float(value or 0) for key, _, value in stage_rows if key == "closed_won")
    prospects = await cohort.prospects_added(session, days)
    return MarketingSummary(
        days=days,
        funnel=funnel,
        prospects_added=prospects,
        mql_people=prospects,
        hours_to_first_touch=round(statistics.median(waits), 1) if waits else None,
        pickup=PickupCounts(unassigned=states.count("unassigned"), waiting=states.count("waiting"), overdue=states.count("overdue")),
        pickup_window_hours=int(PICKUP_WINDOW.total_seconds() // 3600),
        pipeline=[StageTile(key=key, label=name, count=counts.get(key, 0)) for key, name in PIPELINE_STAGES],
        won_value=round(won_value, 2),
        channels=channels,
    )


def _pipeline_counts(days: int):
    sub = _pipeline_stmt(days, [key for key, _ in PIPELINE_STAGES]).subquery()
    return select(sub.c.milestone_key, func.count(), func.sum(case((sub.c.milestone_key == "closed_won", sub.c.value), else_=0))).group_by(
        sub.c.milestone_key
    )


async def _people(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, PersonRef]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return {user.id: PersonRef(id=user.id, name=user.name) for user in await session.scalars(select(UserRecord).where(UserRecord.id.in_(wanted)))}


async def live_deals(session: AsyncSession, account_ids: list[uuid.UUID]) -> dict[uuid.UUID, LiveDeal]:
    """Each account's most recently moved deal that isn't deleted: where the account sits in the pipeline now."""
    if not account_ids:
        return {}
    settings = await deal_stages.load(session)
    stages = {stage.id: stage for stage in settings.stages}
    moved = func.coalesce(DealRecord.stage_entered_at, DealRecord.created_at)
    rows = (
        await session.execute(
            select(DealRecord.id, DealRecord.name, DealRecord.stage, DealRecord.company_id)
            .where(DealRecord.company_id.in_(account_ids), DealRecord.pipeline_type == "deal", DealRecord.deleted_at.is_(None))
            .order_by(moved.asc())
        )
    ).all()
    found: dict[uuid.UUID, LiveDeal] = {}
    for row in rows:  # oldest first, so the latest move wins
        stage = stages.get(row.stage)
        found[row.company_id] = LiveDeal(
            id=row.id, name=row.name, stage=row.stage, stage_label=stage.label if stage else row.stage.replace("_", " ").title(),
            stage_group=stage.group if stage else "active",
        )  # fmt: skip
    return found


async def accounts(session: AsyncSession, days: int, *, reached: str | None, missing: str | None, channel: str | None, pickup: str | None = None) -> list[MarketingAccount]:
    """The leads behind a funnel step or channel, or the ones still missing a step (the pickup and demo queues)."""
    leads = await cohort.leads(session, days)
    if reached:
        leads = [lead for lead in leads if REACHED[reached](lead)]
    if missing:
        leads = [lead for lead in leads if not REACHED[missing](lead)]
    if channel is not None:
        leads = [lead for lead in leads if lead.channel == channel.strip()]
    now = utc_now_naive()
    if pickup:
        leads = [lead for lead in leads if lead.pickup(now) == pickup]
    # Queues read oldest first, so whoever has waited longest is on top; drill-downs newest first.
    leads = leads[:MAX_ROWS] if (missing or pickup) else list(reversed(leads))[:MAX_ROWS]
    label = await cohort.channel_labels(session)
    people = await _people(session, {lead.sdr_id for lead in leads} | {lead.owner_id for lead in leads})
    deals = await live_deals(session, [lead.id for lead in leads])
    return [
        MarketingAccount(
            id=lead.id, name=lead.name, channel=lead.channel, channel_label=label(lead.channel), added_at=lead.added_at,
            sdr=people.get(lead.sdr_id) if lead.sdr_id else None, owner=people.get(lead.owner_id) if lead.owner_id else None,
            assigned_at=lead.assigned_at, first_touch_at=lead.first_touch_at, pickup=lead.pickup(now), nudged=lead.nudged,
            demo_scheduled=lead.demo_scheduled, demo_done=lead.demo_done, won=lead.won, shared=lead.shared, deal=deals.get(lead.id),
        )  # fmt: skip
        for lead in leads
    ]


def _deal_asset(attribution: object, by_id: dict[str, str], by_key: dict[str, str]) -> dict[str, str | None]:
    data = attribution if isinstance(attribution, dict) else {}
    key = str(data.get("asset") or "").strip()
    asset_id = str(data.get("asset_id") or "").strip()
    title = by_id.get(asset_id) or by_id.get(by_key.get(key.lower(), ""))
    return {"asset": key or None, "asset_title": title}


async def pipeline_deals(session: AsyncSession, days: int, milestone: str) -> list[MarketingDeal]:
    """The marketing deals behind one pipeline tile, latest first."""
    rows = (await session.execute(_pipeline_stmt(days, [milestone]).order_by(milestones.c.first_reached_at.desc()).limit(MAX_ROWS))).all()
    people = await _people(session, {row.assigned_to_id for row in rows} | {row.sdr_id for row in rows})
    by_id, by_key = await _asset_titles(session)
    return [
        MarketingDeal(
            id=row.id, name=row.name or "Untitled deal", **_deal_asset(row.marketing_attribution, by_id, by_key),
            account=DealAccount(id=row.account_id, name=row.account_name) if row.account_id else None,
            owner=people.get(row.assigned_to_id) if row.assigned_to_id else None, sdr=people.get(row.sdr_id) if row.sdr_id else None,
            reached_at=row.first_reached_at, meeting_date=row.close_date_est, meeting_with=row.meeting_booked_with,
            value=float(row.value) if row.value is not None else None, currency=(row.currency_code or "USD").upper(),
            events=[str(e) for e in row.events or []],
        )  # fmt: skip
        for row in rows
    ]
