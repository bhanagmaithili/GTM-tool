"""What the brief pack agent is told about an event's logistics: the rows as they are when the run starts (never a copy kept from earlier)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.logistics_overview import overview
from gtm.modules.events.models import EventRecord
from gtm.platform import workspace


def _text(value: Any) -> Any:
    return str(value) if value is not None and not isinstance(value, (bool, int, float, str)) else value


def _money(item: Any) -> dict[str, Any]:
    return {"amount": _text(item.amount), "currency": item.currency, "vat_included": item.vat_included} if item.amount is not None else {}


async def live_logistics(session: AsyncSession, event: EventRecord, traveller_id: uuid.UUID | None, now: datetime) -> tuple[dict[str, Any], dict[str, Any]]:
    """(logistics, booth) read from the logistics tables now. With a traveller named, only that person's trip is in it."""
    before = workspace.current(session)
    workspace.scope(session, getattr(event, "workspace", None) or "sales")  # a Partnership event's rows sit in its own workspace
    try:
        data = await overview(session, event.id, False, now)
    finally:
        workspace.scope(session, before)
    off = sorted(getattr(data, "not_applicable", None) or [])  # sections marked Not Applicable on the Logistics tab
    trips = [t for t in data.travellers if traveller_id is None or t.user.id == traveller_id]
    travel = [
        {"traveller": t.user.name, "international": t.international, "region": t.region, "due_date": _text(t.due_date),
         "items": [{"item": i.label, "status": i.status, "note": i.note, **_money(i)} for i in t.items if i.status != "not_needed"]}
        for t in trips
    ]  # fmt: skip
    logistics = {
        "not_applicable_sections": off,  # sections marked Not Applicable: the pack says nothing about them
        "travel": travel,
        "goodies": [{"item": g.item, "qty": g.qty, "for_guest": g.assigned_guest, "given": g.given_at is not None} for g in data.goodies],
        "shipments": [{"from": x.from_place, "to": x.to_place, "carrier": x.carrier, "tracking": x.tracking, "eta": _text(x.eta), "status": x.status, "items": x.items} for x in data.shipments if x.status != "not_needed"],
        "promotion": [{"type": p.type, "title": p.title, "status": p.status, "link": p.link} for p in data.promotions if p.status != "not_needed"],
        "onsite_tests": [{"test": c.name, "status": c.status} for c in data.onsite if c.status != "not_needed"],
    }  # fmt: skip
    booth = {"items": [{"group": b.group, "item": b.name, "qty": b.qty, "status": b.status, "supplier": b.supplier, "note": b.note, "due_date": _text(b.due_date), **_money(b)} for b in data.booth if b.status != "not_needed"]}
    for section, keys in (("travel", ("travel",)), ("goodies", ("goodies",)), ("shipments", ("shipments",)), ("promotion", ("promotion",)), ("onsite", ("onsite_tests",))):
        if section in off:
            for key in keys:
                logistics[key] = []
    if "booth" in off:
        booth = {"items": []}
    return logistics, booth
