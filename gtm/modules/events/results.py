"""An event's Results: goals beside what actually happened, worked out from what already exists on every read. Nothing is stored and nothing is sent.

How nothing is counted twice:
- Meetings: each meeting tagged to the event counts once, whatever its type; cancelled ones are left out.
- Demos: one per account (a lead without an account counts as itself). A lead whose outcome is "demo scheduled" and a demo meeting tagged to the event for the same
  account are one demo. A meeting that is a demo counts once under meetings and once under demos: two different measures, each counted once.
- Deals: a deal is counted once however many leads point at it.
- Cost: spend lines plus approved requests that no line points at. A line linked to an approval request is that request's money, not extra. Pending requests are
  shown apart. Money is per currency and never added across currencies.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.events import accounts_service, approvals, config
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events.accounts_booth import _meetings
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.modules.events.results_schemas import (
    Actuals, Breakdown, DealsActual, GroupRow, LeadsActual, GoalProgress, MoneyGoal, SpendActual, TierFigures, Unmatched, UnmatchedScan,
)
from gtm.modules.events.spend_lines_models import EventSpendLineRecord
from gtm.modules.events.spend_schemas import SpendAmount
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform import workspace

COUNTING_NOTE = (
    "How this is counted: each meeting tagged to the event counts once (cancelled ones are left out). A demo is one per account, so a lead marked demo scheduled and a demo meeting for the "
    "same account are one demo; a meeting that is also a demo counts once as a meeting and once as a demo. A deal counts once however many leads point at it. Cost is the spend lines plus "
    "approved requests no line points at, so a line linked to a request is not counted twice. Money stays in its own currency and is never added across currencies."
)
NOT_ON_LIST = "not_on_the_list"
NOT_ON_LIST_LABEL = "Not on the event's list"
RATINGS = (("hot", "Hot"), ("warm", "Warm"), ("cold", "Cold"))
Pot = dict[str, int]  # currency -> cents


def _cents(value: Any) -> int:
    return int((value * 100).to_integral_value())


def _amounts(pot: Pot) -> list[SpendAmount]:
    return [SpendAmount(currency=c, amount_cents=n) for c, n in sorted(pot.items()) if n]


def _tier1(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower().replace(" ", "").replace("-", "").replace("_", "") in {"1", "tier1", "t1"}


async def _meeting_rows(session: AsyncSession, event_id: uuid.UUID) -> list[Any]:
    m = _meetings
    return list((await session.execute(select(m.c.id, m.c.company_id, m.c.status, m.c.meeting_type).where(m.c.event_id == event_id, m.c.status.is_distinct_from("cancelled")))).all())


async def _lead_rows(session: AsyncSession, event_id: uuid.UUID) -> list[Any]:
    d = EventLeadDetailRecord
    return list((await session.execute(
        select(d.lead_id, d.rating, d.outcome, d.end_status, d.deal_id, d.captured_at, Lead.account_id, Lead.company_name, Lead.domain, Lead.first_name, Lead.last_name, Lead.email)
        .join(Lead, Lead.id == d.lead_id).where(d.event_id == event_id, d.workspace == workspace.current(session)).order_by(d.captured_at)
    )).all())  # fmt: skip


async def _spend(session: AsyncSession, event: EventRecord) -> tuple[Pot, Pot, Pot, Pot]:
    """Spend lines, approved requests not on a line, the cost (those two together) and pending requests, each per currency."""
    ws = workspace.current(session)
    lines: Pot = defaultdict(int)
    linked: set[uuid.UUID] = set()
    for line in (await session.scalars(select(EventSpendLineRecord).where(EventSpendLineRecord.event_id == event.id, EventSpendLineRecord.workspace == ws))).all():
        lines[line.currency.upper()] += _cents(line.amount)
        if line.approval_id:
            linked.add(line.approval_id)
    free: Pot = defaultdict(int)
    pending: Pot = defaultdict(int)
    rec = EventApprovalRecord
    for rid, st, currency, amount in (await session.execute(
        select(rec.id, rec.status, rec.currency, rec.amount_cents).where(rec.event_id == event.id, rec.workspace == ws, rec.amount_cents.is_not(None), rec.status.in_((approvals.APPROVED, approvals.WAITING, approvals.MORE_INFO)))
    )).all():  # fmt: skip
        code = (currency or event.currency or "USD").upper()
        if st == approvals.APPROVED and rid not in linked:
            free[code] += int(amount)
        elif st != approvals.APPROVED:
            pending[code] += int(amount)
    cost: Pot = defaultdict(int)
    for pot in (lines, free):
        for code, n in pot.items():
            cost[code] += n
    return lines, free, cost, pending


async def _deals(session: AsyncSession, event: EventRecord, ids: set[uuid.UUID]) -> DealsActual:
    if not ids:
        return DealsActual(count=0, without_amount=0, amounts=[])
    pot: Pot = defaultdict(int)
    found = without = 0
    for value, code in (await session.execute(select(DealRecord.value, DealRecord.currency_code).where(DealRecord.id.in_(ids), DealRecord.deleted_at.is_(None)))).all():
        found += 1
        if value is None:
            without += 1
        else:
            pot[(code or event.currency or "USD").upper()] += _cents(value)
    return DealsActual(count=found, without_amount=without, amounts=_amounts(pot))


def _counts(rows: list[Any], column: str, order: list[tuple[str, str]], other: str) -> list[Breakdown]:
    seen: dict[str, int] = defaultdict(int)
    for row in rows:
        seen[getattr(row, column) or ""] += 1
    labels = dict(order)
    out = [Breakdown(key=k, label=lab, count=seen.pop(k, 0)) for k, lab in order]
    out += [Breakdown(key=k or "unset", label=labels.get(k) or (k or other), count=n) for k, n in sorted(seen.items())]
    return [b for b in out if b.count or b.key in labels]


async def compute(session: AsyncSession, event: EventRecord) -> tuple[Actuals, list[GroupRow], bool, Unmatched]:
    """Everything the page shows as 'what happened', plus the groups, whether the Tier 1 column exists, and the scans not in the CRM."""
    meetings, leads = await _meeting_rows(session, event.id), await _lead_rows(session, event.id)
    # Demos: one per account (or per lead with no account).
    demo_keys: dict[str, uuid.UUID | None] = {}
    for row in leads:
        if row.outcome == "demo_scheduled":
            demo_keys.setdefault(f"a:{row.account_id}" if row.account_id else f"l:{row.lead_id}", row.account_id)
    for row in meetings:
        if row.meeting_type == "demo":
            demo_keys.setdefault(f"a:{row.company_id}" if row.company_id else f"m:{row.id}", row.company_id)
    lines, free, cost, pending = await _spend(session, event)
    cost_per = None
    if len(cost) == 1 and meetings:
        (code, total), = cost.items()
        cost_per = SpendAmount(currency=code, amount_cents=round(total / len(meetings)))
    per_currency = [SpendAmount(currency=code, amount_cents=round(total / len(meetings))) for code, total in sorted(cost.items())] if meetings else []
    deals = await _deals(session, event, {r.deal_id for r in leads if r.deal_id})
    ends = [(w, w[0].upper() + w[1:]) for w in config.lead_end_statuses(await config.get(session))]
    actuals = Actuals(
        meetings=len(meetings), meetings_held=sum(1 for r in meetings if r.status == "completed"), demos=len(demo_keys),
        leads=LeadsActual(total=len(leads), by_rating=_counts(leads, "rating", [*RATINGS], "No rating"), by_end_status=_counts(leads, "end_status", [("", "Open"), *ends], "Open")), deals=deals,
        spend=SpendActual(spend_lines=_amounts(lines), approved_not_on_a_line=_amounts(free), cost=_amounts(cost), pending=_amounts(pending), cost_per_meeting=cost_per, cost_per_meeting_by_currency=per_currency),
    )  # fmt: skip
    # Groups: the event's accounts by group now; meetings, demos and replies fall in their account's group.
    listed = await accounts_service.list_accounts(session, event.id, can_edit=False)
    group_of = {i.account_id: i.group for i in listed.items if i.account_id}
    tier_col = getattr(AccountRecord, "abm_tier", None)  # no such field yet: the Tier 1 column stays hidden until it exists
    tiers = dict((await session.execute(select(AccountRecord.id, tier_col).where(AccountRecord.id.in_(list(group_of))))).tuples().all()) if tier_col is not None and group_of else {}
    rows = {g: GroupRow(group=g, label=v.GROUP_LABELS[g], accounts=0, replies=0, meetings=0, demos=0, tier1=TierFigures(accounts=0, replies=0, meetings=0) if tier_col is not None else None) for g in v.GROUPS}
    rows[NOT_ON_LIST] = GroupRow(group=NOT_ON_LIST, label=NOT_ON_LIST_LABEL, accounts=0, replies=0, meetings=0, demos=0, tier1=TierFigures(accounts=0, replies=0, meetings=0) if tier_col is not None else None)

    def put(account_id: uuid.UUID | None, field: str, n: int = 1) -> None:
        row = rows[group_of.get(account_id, NOT_ON_LIST)] if account_id else rows[NOT_ON_LIST]
        setattr(row, field, getattr(row, field) + n)
        if row.tier1 is not None and _tier1(tiers.get(account_id)):
            setattr(row.tier1, field, getattr(row.tier1, field) + n)

    for item in listed.items:  # a row not matched to an account yet is still one of the event's companies
        rows[item.group].accounts += 1
        if rows[item.group].tier1 is not None and item.account_id and _tier1(tiers.get(item.account_id)):
            rows[item.group].tier1.accounts += 1  # type: ignore[union-attr]
    for row in meetings:
        put(row.company_id, "meetings")
    for account_id in demo_keys.values():
        put(account_id, "demos")
    e, p = EnrollmentRecord, ProspectRecord
    for _contact, company_id in (await session.execute(select(e.contact_id, p.company_id).join(p, p.id == e.contact_id).where(e.event_id == event.id, e.replied_at.is_not(None)).distinct())).all():
        put(company_id, "replies")
    groups = [r for r in rows.values() if r.group != NOT_ON_LIST or r.meetings or r.demos or r.replies]
    nobody = [r for r in leads if not r.account_id]
    items = [
        UnmatchedScan(lead_id=r.lead_id, name=r.company_name or r.domain or "No company given", domain=r.domain, person=" ".join(x for x in (r.first_name, r.last_name) if x) or r.email, rating=r.rating, captured_at=r.captured_at)
        for r in nobody[:200]
    ]  # fmt: skip
    return actuals, groups, tier_col is not None, Unmatched(count=len(nobody), items=items)


def money_goal(amount: Any, currency: str | None, actual: list[SpendAmount]) -> MoneyGoal:
    """A money goal against the actual in the goal's own currency; the actual in other currencies is shown beside it, never converted."""
    if amount is None or not currency:
        return MoneyGoal(actual=actual)
    here = next((a.amount_cents for a in actual if a.currency == currency), 0)
    goal = _cents(amount)
    return MoneyGoal(goal_cents=goal, currency=currency, actual_cents=here, delta_cents=here - goal, actual=actual)


def measure(goal: int | None, actual: int) -> GoalProgress:
    return GoalProgress(goal=goal, actual=actual, delta=None if goal is None else actual - goal)




async def tile_figures(session: AsyncSession, event: EventRecord) -> dict[str, object]:
    """The numbers a tile reads for one event (E49-3): pipeline from the event's leads and cost per meeting, each per currency and never converted.

    Keys: ``meetings`` (count), ``leads`` (count), ``deals`` (count), ``pipeline`` ({currency: cents}), ``cost`` ({currency: cents}), ``cost_per_meeting`` ({currency: cents}), ``as_of`` (UTC date).
    """
    from datetime import UTC, datetime

    actuals, _groups, _tier, _unmatched = await compute(session, event)
    return {
        "meetings": actuals.meetings, "leads": actuals.leads.total, "deals": actuals.deals.count,
        "pipeline": {a.currency: a.amount_cents for a in actuals.deals.amounts}, "cost": {a.currency: a.amount_cents for a in actuals.spend.cost},
        "cost_per_meeting": {a.currency: a.amount_cents for a in actuals.spend.cost_per_meeting_by_currency}, "as_of": datetime.now(UTC).date().isoformat(),
    }
