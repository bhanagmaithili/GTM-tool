"""The event spend view: what each event is expected to cost, what has been entered in its logistics, and what its approval requests ask for.

Read only and computed on every call; nothing is stored. Money is kept per currency and never converted or added across currencies.
Only APPROVED requests count as approved spend; requests still waiting are shown apart as pending approval, and rejected or withdrawn
ones in neither. Payments (``event_payables``) are not read: there is no 'paid' number here.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import approvals, spend_lines
from gtm.modules.events.logistics_models import EventBoothItemRecord, EventGoodiesAllocRecord, EventShipmentRecord, EventTravellerRecord, GoodiesInventoryRecord
from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.modules.events.spend_schemas import CategorySpend, EventSpend, SpendAmount, SpendColumns, SpendEvent
from gtm.platform import workspace
from gtm.platform.errors import Forbidden
from gtm.platform.auth import Actor

READ_CAPABILITIES = ("view_event_finance", "manage_events", "manage_sourcing")  # the same people as the Approvals page
CATEGORIES = ("travel", "booth", "goodies", "shipping", "other")
OTHER_GROUPS = ("Organiser services",)  # organiser fees and services are not booth kit
Pot = dict[str, int]  # currency -> cents


def require_reader(actor: Actor) -> None:
    if not any(actor.can(capability) for capability in READ_CAPABILITIES):
        raise Forbidden("Seeing event spend isn't part of your role.")


def cents(value: Decimal | float | str | int) -> int:
    return int((Decimal(str(value)) * 100).to_integral_value())


def lines(pot: Pot) -> list[SpendAmount]:
    return [SpendAmount(currency=c, amount_cents=n) for c, n in sorted(pot.items()) if n]


class _Sheet:
    """Per event: money by currency for expected cost, each logistics category, approved and pending."""

    def __init__(self) -> None:
        self.expected: Pot = defaultdict(int)
        self.logistics: dict[str, Pot] = {c: defaultdict(int) for c in CATEGORIES}
        self.approved: Pot = defaultdict(int)
        self.pending: Pot = defaultdict(int)
        self.lines: Pot = defaultdict(int)

    def columns(self) -> dict[str, object]:
        return {"expected_cost": lines(self.expected), "logistics": [CategorySpend(category=c, amounts=lines(self.logistics[c])) for c in CATEGORIES], "approved": lines(self.approved), "pending": lines(self.pending), "spend_lines": lines(self.lines)}  # type: ignore[arg-type]


def _add(pot: Pot, currency: str | None, amount: int, fallback: str) -> None:
    if amount:
        pot[(currency or fallback).upper()] += amount


async def _logistics(session: AsyncSession, sheets: dict[uuid.UUID, _Sheet], currency_of: dict[uuid.UUID, str], off: dict[uuid.UUID, frozenset[str]]) -> None:
    """``off``: per event, the logistics sections marked Not Applicable. Their rows, and any row set to Not Applicable, cost nothing."""
    ws = workspace.current(session)
    booth = EventBoothItemRecord
    for event_id, group, currency, total in (await session.execute(
        select(booth.event_id, booth.group, booth.currency, func.sum(booth.amount)).where(booth.workspace == ws, booth.amount.is_not(None), booth.status.is_distinct_from("covered_by_package"), booth.status.is_distinct_from("not_needed")).group_by(booth.event_id, booth.group, booth.currency)
    )).all():  # covered by the organiser's package: not a separate cost
        if event_id in sheets and "booth" not in off[event_id]:
            _add(sheets[event_id].logistics["other" if group in OTHER_GROUPS else "booth"], currency, cents(total), currency_of[event_id])
    ship = EventShipmentRecord
    for event_id, currency, total in (await session.execute(select(ship.event_id, ship.currency, func.sum(ship.amount)).where(ship.workspace == ws, ship.amount.is_not(None), ship.status != "not_needed").group_by(ship.event_id, ship.currency))).all():
        if event_id in sheets and "shipments" not in off[event_id]:
            _add(sheets[event_id].logistics["shipping"], currency, cents(total), currency_of[event_id])
    alloc, inv = EventGoodiesAllocRecord, GoodiesInventoryRecord
    for event_id, currency, total in (await session.execute(
        select(alloc.event_id, inv.currency, func.sum(alloc.qty * inv.unit_amount)).join(inv, inv.id == alloc.item_id).where(alloc.workspace == ws, inv.unit_amount.is_not(None)).group_by(alloc.event_id, inv.currency)
    )).all():
        if event_id in sheets and "goodies" not in off[event_id]:
            _add(sheets[event_id].logistics["goodies"], currency, cents(total), currency_of[event_id])
    for traveller in (await session.scalars(select(EventTravellerRecord).where(EventTravellerRecord.workspace == ws))).all():
        if traveller.event_id not in sheets or "travel" in off[traveller.event_id]:
            continue
        for item in (traveller.items or {}).values():
            if isinstance(item, dict) and item.get("status") != "not_needed" and item.get("amount") not in (None, ""):
                _add(sheets[traveller.event_id].logistics["travel"], item.get("currency"), cents(item["amount"]), currency_of[traveller.event_id])


async def build(session: AsyncSession, *, year: int | None = None, status: str | None = None) -> EventSpend:
    query = select(EventRecord).order_by(EventRecord.date_start.desc().nulls_last(), EventRecord.name)
    years = sorted({y for y in (await session.scalars(select(EventRecord.edition_year).distinct())).all() if y}, reverse=True)
    if year is not None:
        query = query.where(EventRecord.edition_year == year)
    if status:
        query = query.where(EventRecord.status == status)
    events = list((await session.scalars(query)).all())
    sheets = {e.id: _Sheet() for e in events}
    currency_of = {e.id: (e.currency or "USD") for e in events}
    for e in events:
        if e.expected_cost_cents:
            _add(sheets[e.id].expected, e.currency, int(e.expected_cost_cents), "USD")
    if events:
        rec = EventApprovalRecord
        for event_id, st, currency, total in (await session.execute(
            select(rec.event_id, rec.status, rec.currency, func.sum(rec.amount_cents)).where(rec.amount_cents.is_not(None), rec.status.in_((approvals.APPROVED, approvals.WAITING, approvals.MORE_INFO))).group_by(rec.event_id, rec.status, rec.currency)
        )).all():
            if event_id in sheets:
                _add(sheets[event_id].approved if st == approvals.APPROVED else sheets[event_id].pending, currency, int(total), currency_of[event_id])
        await _logistics(session, sheets, currency_of, {e.id: frozenset(e.logistics_not_applicable or ()) for e in events})
        for event_id, amounts in (await spend_lines.by_event(session, list(sheets))).items():
            for a in amounts:
                sheets[event_id].lines[a.currency] += a.amount_cents
    total = _Sheet()
    for sheet in sheets.values():
        for src, dst in ((sheet.expected, total.expected), (sheet.approved, total.approved), (sheet.pending, total.pending), (sheet.lines, total.lines), *((sheet.logistics[c], total.logistics[c]) for c in CATEGORIES)):
            for currency, amount in src.items():
                dst[currency] += amount  # the same currency only: a pot is one currency's money
    rows = [SpendEvent(id=e.id, name=e.name, status=e.status, edition_year=e.edition_year, date_start=e.date_start, date_end=e.date_end, **sheets[e.id].columns()) for e in events]  # type: ignore[arg-type]
    seen = sorted({a.currency for r in rows for a in (*r.expected_cost, *r.approved, *r.pending, *r.spend_lines, *(x for c in r.logistics for x in c.amounts))})
    return EventSpend(events=rows, totals=SpendColumns(**total.columns()), currencies=seen, years=years)  # type: ignore[arg-type]
